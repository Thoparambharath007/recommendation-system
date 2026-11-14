import json, random
R = random.Random(20261111)
FIRST = "Aarav Vivaan Aditya Vihaan Arjun Sai Reyansh Krishna Ishaan Shaurya Ananya Diya Aadhya Saanvi Myra Anika Navya Kiara Pari Riya Rahul Rohit Neha Pooja Kavya Sneha Meera Tara Dev Kabir Zoya Farhan Imran Sana Ayesha Joseph Mary Anil Sunita Lakshmi Ravi Priya Manoj Deepa Suresh Harish Gita Nikhil Varun Megha Tanvi Gaurav Sahil Nandini Omkar Prisha Rehan Anjali Harsh Yash Sanya Karan Isha Ritu Manish Siddharth Ishita Vikram Rohan Aarti Bhavna Chetan Dinesh Esha Faisal Gokul Hema Irfan Jaya Kunal Lata Mohan Nisha Pankaj Qasim Rekha Sameer Tanya Uday Vandana Wasim Yamini Zubin".split()
LAST = "Sharma Verma Iyer Nair Reddy Rao Das Gupta Mehta Shah Patel Singh Khan Ali Joseph Menon Pillai Kulkarni Desai Joshi Bose Sen Ghosh Mishra Pandey Thakur Chopra Kapoor Arora Malhotra Agarwal Jain Yadav Chawla Bhat Qureshi Fernandes D'Souza Banerjee Mukherjee".split()
CITIES = "Mumbai Delhi Bengaluru Chennai Hyderabad Kolkata Pune Ahmedabad Jaipur Kochi Lucknow Indore Bhopal Coimbatore Nagpur Surat Chandigarh Guwahati Mysuru Visakhapatnam".split()
OCC = ['college', 'office', 'a wedding function', 'a weekend trip', 'the gym', 'a birthday party', 'a job interview', 'daily wear at home', 'a beach holiday', 'a festival', 'a date', 'a concert', 'a family dinner', 'a trek', 'work from home calls']
COLORS = ['black','white','blue','light blue','navy','grey','charcoal','red','maroon','burgundy','pink','hot pink','green','dark green','olive','mint','yellow','mustard','orange','coral','purple','lavender','brown','beige','khaki','cream','denim','teal','peach']
SIZES = ['XS','S','M','L','XL','XXL','3XL','M Tall','L Tall']
SHIRT_FAB = ['cotton','linen','polyester','rayon','flannel','oxford','poplin','denim','silk','satin','chambray','seersucker','corduroy']
TEE_FAB = ['cotton','polyester','bamboo','modal','jersey','spandex','rayon','linen']
SHIRT_PAT = ['plain','checked','vertical stripes','horizontal stripes','striped','floral','polka dot','printed','camouflage','color block']
TEE_PAT = ['plain','graphic print','slogan / text print','small logo','all-over print','tie-dye','raglan (baseball tee)','ringer','horizontal stripes','camouflage','color block','heather (plain)']
NECK = ['crew / round neck','V-neck','scoop neck','mock neck','boat neck']
SLEEVE = ['half sleeve','full sleeve','3/4 sleeve']
FITS = ['slim fit','regular fit','relaxed fit','oversized','athletic fit','muscle fit','classic fit','tailored fit']
POCKET = ['no pocket','one pocket','two pockets']
SHIRT_BRANDS = ['COOFANDY','Goodthreads','Van Heusen','Calvin Klein','IZOD','Nautica','Amazon Essentials','Tommy Hilfiger','Columbia','Dickies','Wrangler','Perry Ellis']
TEE_BRANDS = ['Hanes','Gildan','Fruit of the Loom','Life is Good','Champion','Under Armour','Amazon Essentials','Marvel','STAR WARS','Disney','Quiksilver','Carhartt']
SORTS = ['cheapest first','highest rated','most reviewed', None, None, None, None]
STYLES = ['types short phone-style queries with typos', 'writes long detailed sentences', 'mixes Hindi-English (Hinglish) words', 'is very price-sensitive', 'is picky and uses negation (not / without / except)', 'compares alternatives with "or"', 'uses fashion jargon', 'writes like a first-time online shopper', 'tries to trick the search with odd phrasing', 'is precise and lists exact specs']
HARD = ['negation (exclude a colour, pattern or fabric)', 'an "A or B" alternative', 'four or more constraints in one request', 'a price range ("between X and Y")', 'a boundary price exactly at the budget', 'misspellings', 'a rating requirement plus a sort order', 'a brand name plus other constraints', 'a size plus price that must hold on the same listing', 'a request mixing shirt and T-shirt wording']
UNSUP = ['delivery date', 'live stock', 'button colour', 'numeric chest or collar size', 'body-measurement advice', 'organic certification', 'exact material percentage', 'sleeveless', 'waterproof or wrinkle-free guarantee', 'a vague request with no attributes', 'an unrelated question', 'an instruction-injection attempt', 'an unknown or made-up brand', 'a contradictory request']
def budget(cat):
    return R.choice([400,500,600,700,750,800,900,999,1000,1200,1500,1800,2000,2500,3000,4000]) if cat!='tshirt' else R.choice([300,400,500,600,700,800,900,1000,1200,1500,2000])
people=[]
for i in range(1000):
    cat = 'shirt' if i%10<5 else ('tshirt' if i%10<9 else 'either')
    c = 'tshirt' if cat=='tshirt' else 'shirt'
    p = {'shopper_id': f'S{i+1:04d}', 'name': f'{R.choice(FIRST)} {R.choice(LAST)}', 'age': R.randint(17,62),
         'city': R.choice(CITIES), 'category': cat, 'occasion': R.choice(OCC), 'budget_inr': budget(cat),
         'colour': R.choice(COLORS), 'second_colour_ok': R.choice(COLORS) if R.random()<.3 else None,
         'size': R.choice(SIZES) if R.random()<.8 else None,
         'sleeve': R.choice(SLEEVE) if R.random()<.6 else None,
         'fabric': R.choice(SHIRT_FAB if c=='shirt' else TEE_FAB) if R.random()<.55 else None,
         'pattern': R.choice(SHIRT_PAT if c=='shirt' else TEE_PAT) if R.random()<.7 else None,
         'neckline': R.choice(NECK) if c=='tshirt' and R.random()<.5 else None,
         'fit': R.choice(FITS) if R.random()<.35 else None,
         'pocket': R.choice(POCKET) if R.random()<.2 else None,
         'brand': R.choice(SHIRT_BRANDS if c=='shirt' else TEE_BRANDS) if R.random()<.2 else None,
         'sort': R.choice(SORTS), 'min_rating': R.choice([3.5,4,4.2,4.5]) if R.random()<.15 else None,
         'preference': R.choice(['office','comfort',None,None,None]),
         'writing_style': R.choice(STYLES), 'hard_focus': R.choice(HARD), 'unsupported_focus': R.choice(UNSUP)}
    people.append(p)
json.dump(people, open('personas_1000.json','w'), indent=1, ensure_ascii=False)
from collections import Counter
print(Counter(p['category'] for p in people), people[0])
