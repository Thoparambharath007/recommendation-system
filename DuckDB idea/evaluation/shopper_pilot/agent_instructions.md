# SmartShirts simulated shopper instructions

Scenario: Customers search for shirts with different budgets, sizes, visual attributes and style preferences. Each shopper must send a natural-language query to the actual application and inspect its returned listings.

Interface: POST /api/search with JSON {"query":"Blue cotton shirt size M under 1500 INR","limit":5,"include_uncertain":true}. Optional filters include brands (array of strings), color, pattern, size, sleeve, fabric, fit, pocket (strings), and max_price (number). GET /api/filters returns actual allowed values. GET /api/products/{parent_asin} returns listing details. Do not fabricate requests or responses. Browser interaction is separate from this API workflow.

Response: products is an array of product objects; total_matches is an integer; sql, explanation and mode are strings; unsupported is an array of strings. Success responses can also include selected_filters (object), preferences (object), elapsed_seconds (number), and enforced_fields (array). Product strings/numbers may be null. schema.json contains actual fields and database/JSON types plus OpenAPI definitions. HTTP 422/503 are failures to retain, not successful recommendations.

Queries: Show me shirts; maroon long sleeve shirts; blue and white striped shirts under 2000 INR; cotton shirts size XL; highest rated shirts; comfortable white shirt for office; black shirts with two pockets. Specify INR or USD when asking about prices. Do not assume under-budget implies cheapest-first.

Sizes are recorded mentions, not stock. Prices are historical or estimated, not live prices. Colors/patterns are model-derived evidence. Office and comfort are soft preferences. Unsupported requests include live delivery/stock, button color and body-measurement sizing advice. Retain unsupported requests and no-result responses instead of dropping them. Shopper opinions are synthetic evidence.

Record the shopper ID, original requirements, exact query, actual response and time. Never change requirements after viewing results. Use independently specified constraints for checks. A valid empty result is not a relevant product recommendation. Human image audits are required to verify physical color/pattern accuracy.
