"""Two descriptions of the same garment classes; agreement is not ground truth."""
BANK_A={
 'tshirt':['a short sleeve T-shirt with a round neckline','a long sleeve crew neck T-shirt made of jersey fabric','a V-neck tee shirt'],
 'polo':['a short sleeve polo shirt with a collar and short button placket','a long sleeve collared polo shirt','a knitted golf polo shirt'],
 'henley':['a collarless short sleeve Henley with a partial button opening','a long sleeve Henley shirt with buttons at the neck','a round neck Henley top with a short button placket'],
 'shirt':['a long sleeve button down collared dress shirt','a short sleeve button up collared shirt','a folded woven dress shirt'],
 'sweatshirt':['a thick fleece crew neck sweatshirt with ribbed cuffs','a hoodless sweatshirt with a ribbed waistband','a quarter zip fleece sweatshirt'],
 'sweater':['a cable knit wool sweater','a knitted crew neck pullover sweater','a knitted V-neck jumper'],
 'hoodie':['a pullover sweatshirt with a hood','a zip up hoodie','a long sleeve hooded top'],
 'jacket':['a zip up outerwear jacket','a denim jacket with metal buttons','a windbreaker or sports track jacket'],
 'blazer':['a tailored blazer with notched lapels','a formal suit jacket','a sports coat with lapels'],
 'tank':['a sleeveless tank top','a sleeveless gym vest','a sleeveless undershirt'],
 'bodysuit':['a one piece bodysuit with a crotch fastening','a dance leotard extending below the waist','a one piece shirt bodysuit'],
 'other':['a pair of pants or shorts','a hat shoes or accessories','a dress skirt or jumpsuit']}
BANK_B={
 'tshirt':['a casual collarless short sleeve tee','a lightweight long sleeved tee without a button opening','a printed or plain cotton jersey T-shirt'],
 'polo':['a casual top with a polo collar and a few buttons','a collared performance polo tee','a long sleeved knitted polo top'],
 'henley':['a tee with a buttoned neckline and no collar','a casual long sleeved top with a Henley neck','a short sleeved top with a short button placket and no collar'],
 'shirt':['a woven shirt with a collar and buttons down the front','a collared business dress shirt','a casual short sleeved woven button front shirt'],
 'sweatshirt':['a heavy hoodless fleece top with ribbed hem and cuffs','a crewneck sweat top','a thick quarter zip sweat top'],
 'sweater':['a textured knit pullover','a woolen jumper with knitted ribbing','a turtleneck knit sweater'],
 'hoodie':['a hooded sweat top','a fleece pullover with a hood','a zip front hooded sweatshirt'],
 'jacket':['an outdoor coat or jacket','a casual jean jacket','a zip front track jacket'],
 'blazer':['a suit coat with lapels and front buttons','a structured tailored sports coat','a business blazer jacket'],
 'tank':['a vest style top with no sleeves','a muscle tank shirt','a sleeveless athletic tank'],
 'bodysuit':['a fitted one piece leotard','a dance top with a brief bottom attached','a shirt joined to a bodysuit bottom'],
 'other':['trousers or short pants','footwear or headwear','a one piece dress or romper']}
PROMPT_BANKS={'a':BANK_A,'b':BANK_B}
