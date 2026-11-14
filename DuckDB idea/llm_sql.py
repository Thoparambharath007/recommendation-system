"""OpenAI-compatible chat transport shared by the structured search-intent extractor.

The live search path never asks a model for SQL: search_intent.py supplies the
prompt and a strict parser, and the application compiles validated requirements
into SQL itself. This module only handles provider configuration and transport.
"""
import json
import os
import time
from urllib.parse import urlparse

import requests

# Transient provider failures are retried once; other statuses fail immediately.
RETRY_STATUSES = {429, 500, 502, 503, 504}
RETRY_DELAY_SECONDS = 1.5


class LLMError(RuntimeError): pass


class LLMResponseError(LLMError):
    """The provider replied, but its content violated the requested contract."""


from pathlib import Path

def reload_env():
    # Re-read DuckDB idea/.env so LLM settings can change without restarting the app (called by app.search).
    try:
        from dotenv import load_dotenv
        load_dotenv(Path(__file__).resolve().parent / '.env', override=True)
    except Exception:
        pass


class LLMClient:
    def __init__(self, base_url=None, api_key=None, model=None, session=None):
        self.base_url = (base_url or os.getenv('LLM_BASE_URL') or os.getenv('OPENAI_BASE_URL') or 'https://api.openai.com/v1').rstrip('/')
        host = urlparse(self.base_url).hostname
        provider_defaults = {'api.openai.com':('OPENAI_API_KEY','gpt-4.1-mini'),
            'integrate.api.nvidia.com':('NVIDIA_API_KEY','nvidia/nemotron-3.5-lightning-30b-a3b'),
            'openrouter.ai':('OPENROUTER_API_KEY','openai/gpt-4.1-mini')}
        key_name, default_model = provider_defaults.get(host, ('LLM_API_KEY',''))
        # Do not forward an unrelated provider's credential to this endpoint.
        self.api_key = api_key or os.getenv('LLM_API_KEY') or os.getenv(key_name,'')
        self.model = model or os.getenv('LLM_MODEL') or default_model
        self.json_mode = os.getenv('LLM_JSON_MODE') or ('prompt' if host == 'integrate.api.nvidia.com' else 'json_object')
        self.direct_answer = host == 'integrate.api.nvidia.com' and self.model == 'nvidia/nemotron-3.5-lightning-30b-a3b'
        self.session = session or requests.Session()

    def _post(self, payload):
        """One retry for network errors and transient HTTP statuses."""
        for attempt in range(2):
            try:
                response = self.session.post(self.base_url + '/chat/completions', json=payload,
                    headers={'Authorization':'Bearer ' + self.api_key, 'Content-Type':'application/json'}, timeout=(10,45))
            except requests.RequestException as exc:
                if attempt == 0:
                    time.sleep(RETRY_DELAY_SECONDS); continue
                raise LLMError('Cannot reach the configured LLM endpoint; check network and LLM_BASE_URL.') from exc
            if response.status_code in RETRY_STATUSES and attempt == 0:
                time.sleep(RETRY_DELAY_SECONDS); continue
            return response

    def _generate(self, query, schema, system, parser):
        if not self.api_key: raise LLMError('Add your selected provider key as LLM_API_KEY in DuckDB idea/.env, then restart the app.')
        if not self.model: raise LLMError('Set LLM_MODEL for your compatible provider.')
        payload = {'model':self.model, 'messages':[{'role':'system','content':system + '\nCatalog schema and vocabulary:\n' + json.dumps(schema)},
                    {'role':'user','content':query}], 'max_tokens':800, 'temperature':0}
        if self.direct_answer:
            payload['chat_template_kwargs'] = {'enable_thinking':False}
        if self.json_mode == 'json_object': payload['response_format'] = {'type':'json_object'}
        elif self.json_mode != 'prompt': raise LLMError('LLM_JSON_MODE must be prompt or json_object.')
        # Optional ordered fallbacks (LLM_MODEL_FALLBACKS, comma-separated) are tried only
        # when the provider refuses a model with a rate-limit or availability status.
        models = [self.model] + [m.strip() for m in os.getenv('LLM_MODEL_FALLBACKS', '').split(',') if m.strip() and m.strip() != self.model]
        self.last_model = None
        for model in models:
            payload['model'] = model
            response = self._post(payload)
            if response.status_code == 200:
                self.last_model = model; break
            if response.status_code not in (402, 403, 404, 429, 503):
                break
        if response.status_code != 200:
            raise LLMError(f'LLM API returned HTTP {response.status_code} from {urlparse(self.base_url).hostname} (models tried: {", ".join(models)}); check key, model access and account quota.')
        try: content = response.json()['choices'][0]['message']['content']
        except (ValueError,KeyError,IndexError,TypeError) as exc: raise LLMError('Provider response has no chat completion content.') from exc
        try: return parser(content)
        except ValueError as exc: raise LLMResponseError(str(exc)) from exc
