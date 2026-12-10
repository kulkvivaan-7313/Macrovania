#This Python file will contain all the functions that will be used to get stock data from the API.
STOCKS = {
    "NVDA": {
        "name": "NVIDIA Corporation",
        "category": "Technology",
        "sector": "Semiconductors",
        "exchange": "NASDAQ",
    },
    "TSLA": {
        "name": "Tesla, Inc.",
        "category": "Automobiles",
        "sector": "Electric Vehicles",
        "exchange": "NASDAQ",

    },
    "META": {
        "name": "Meta Platforms, Inc.",
        "category": "Technology",
        "sector": "Internet Content & Information",
        "exchange": "NASDAQ",

    },
    "ACGL": {
        "name": "Arch Capital Group Ltd.",
        "category": "Financials",
        "sector": "Insurance",
        "exchange": "NASDAQ",
    },
    "CECO": {
        "name": "CECO Environmental Corp.",
        "category": "Industrials",
        "sector": "Environmental, Facilities & Services",
        "exchange": "NASDAQ",

    },
    "AMZN": {
        "name": "Amazon.com, Inc.",
        "category": "Technology",
        "sector": "Internet Retail",
        "exchange": "NASDAQ",

    },
    "MSFT": {
        "name": "Microsoft Corporation",
        "category": "Technology",
        "sector": "Software—Infrastructure",
        "exchange": "NASDAQ",

    },
    "GOOGL": {
        "name": "Alphabet Inc.",
        "category": "Technology",
        "sector": "Internet Content & Information",
        "exchange": "NASDAQ",

    },
    "AAPL": {
        "name": "Apple Inc.",
        "category": "Technology",
        "sector": "Consumer Electronics",
        "exchange": "NASDAQ",

    },
    "TTWO": {
        "name": "Take-Two Interactive Software, Inc.",
        "category": "Technology",
        "sector": "Electronic Gaming & Multimedia",
        "exchange": "NASDAQ",

    },
    "GM": {
        "name": "General Motors Company",
        "category": "Automobiles",
        "sector": "Automobiles",
        "exchange": "NYSE",
    },
    "TM": {
        "name": "Toyota Motor Corporation",
        "category": "Automobiles",
        "sector": "Automobiles",
        "exchange": "NYSE",
    },
    "HMC": {
        "name": "Honda Motor Co., Ltd.",
        "category": "Automobiles",
        "sector": "Automobiles",
        "exchange": "NYSE",
    },
    "MCD": {
        "name": "McDonald's Corporation",
        "category": "Consumer Cyclical",
        "sector": "Restaurants",
        "exchange": "NYSE",
    },
    "YUM": {
        "name": "Yum! Brands, Inc.",
        "category": "Consumer Cyclical",
        "sector": "Restaurants",
        "exchange": "NYSE",
        "description": "Yum! Brands, is a company that represents KFC, Taco Bell and Pizza Hut."
    },
    "QSR": {
        "name": "Restaurant Brands International Inc.",
        "category": "Consumer Cyclical",
        "sector": "Restaurants",
        "exchange": "NYSE",
        "description": "Restaurant Brands International is a company that represents Burger King, Tim Hortons and Popeyes."
    },
    "WEN": {
        "name": "The Wendy's Company",
        "category": "Consumer Cyclical",
        "sector": "Restaurants",
        "exchange": "NASDAQ",
        "description": "Wendy's is a fast-food restaurant chain that specializes in hamburgers, chicken sandwiches, and salads."
    },
    "DPZ": {
        "name": "Domino's Pizza, Inc.",
        "category": "Consumer Cyclical",
        "sector": "Restaurants",
        "exchange": "NYSE",
        "description": "Domino's Pizza is a pizza delivery and carryout chain that operates in over 90 countries."
    },
    "CMG": {
        "name": "Chipotle Mexican Grill, Inc.",
        "category": "Consumer Cyclical",
        "sector": "Restaurants",
        "exchange": "NYSE",
        "description": "Chipotle is a fast-casual restaurant chain that specializes in burritos and tacos."
    },
    "SBUX": {
        "name": "Starbucks Corporation",
        "category": "Consumer Cyclical",
        "sector": "Restaurants",
        "exchange": "NASDAQ",
        "description": "Starbucks is a coffeehouse chain that operates in over 80 countries."

    },
    "CAVA": {
        "name": "CAVA Group, Inc.",
        "category": "Consumer Cyclical",
        "sector": "Restaurants",
        "exchange": "NYSE",
        "description": "CAVA is a fast-casual restaurant chain that specializes in Mediterranean cuisine."
    },
    "WING": {
        "name": "Wingstop Inc.",
        "category": "Consumer Cyclical",
        "sector": "Restaurants",
        "exchange": "NASDAQ",
        "description": "Wingstop is a fast-casual restaurant chain that specializes in chicken wings."
    },
    "BROS": {
        "name": "Dutch Bros Inc.",
        "category": "Consumer Cyclical",
        "sector": "Restaurants",
        "exchange": "NYSE",
        "description": "Dutch Bros is a drive-thru coffee chain that operates in the western United States."
    },
    "WMT": {
        "name": "Walmart Inc.",
        "category": "Consumer Defensive",
        "sector": "Discount Stores",
        "exchange": "NYSE",
        "description": "Walmart is a multinational retail corporation that operates a chain of hypermarkets, discount department stores, and grocery stores."
    },
    "COST": {
        "name": "Costco Wholesale Corporation",
        "category": "Consumer Defensive",
        "sector": "Discount Stores",
        "exchange": "NASDAQ",
        "description": "Costco is a membership-only warehouse club that provides a wide selection of merchandise."
    },
    "TGT": {
        "name": "Target Corporation",
        "category": "Consumer Defensive",
        "sector": "Discount Stores",
        "exchange": "NYSE",
        "description": "Target is a retail corporation that operates a chain of discount department stores and grocery stores."
    },
    "HD": {
        "name": "The Home Depot, Inc.",
        "category": "Consumer Cyclical",
        "sector": "Home Improvement Retail",
        "exchange": "NYSE",
        "description": "Home Depot is a home improvement retailer that sells tools, construction products, and services."
    },
    "LOW": {
        "name": "Lowe's Companies, Inc.",
        "category": "Consumer Cyclical",
        "sector": "Home Improvement Retail",
        "exchange": "NYSE",
        "description": "Lowe's is a home improvement retailer that sells tools, construction products, and services."

    },
    "TJX": {
        "name": "The TJX Companies, Inc.",
        "category": "Consumer Defensive",
        "sector": "Apparel Retail",
        "exchange": "NYSE",
        "description": "TJX is an off-price retailer that sells apparel and home fashions."

    },
    "DG": {
        "name": "Dollar General Corporation",
        "category": "Consumer Defensive",
        "sector": "Discount Stores",
        "exchange": "NYSE",
        "description": "Dollar General is a discount retailer that sells a variety of merchandise, including food, cleaning supplies, and clothing."
    },
    "DLTR": {
        "name": "Dollar Tree, Inc.",
        "category": "Consumer Defensive",
        "sector": "Discount Stores",
        "exchange": "NASDAQ",
        "description": "Dollar Tree is a discount variety store that sells items for $1(or $1.25 lol) or less."
    },
    "BBY": {
        "name": "Best Buy Co., Inc.",
        "category": "Consumer Cyclical",
        "sector": "Electronics Retail",
        "exchange": "NYSE",
        "description": "Best Buy is a multinational consumer electronics retailer that sells a wide range of products, including computers, mobile phones, and home appliances."

    },
    "KR": {
        "name": "The Kroger Co.",
        "category": "Consumer Defensive",
        "sector": "Grocery Stores",
        "exchange": "NYSE",
        "description": "Kroger is a retail company that operates supermarkets and multi-department stores."
    },
    "MAR": {
        "name": "Marriott International, Inc.",
        "category": "Consumer Cyclical",
        "sector": "Hotels",
        "exchange": "NASDAQ",
        "description": "Marriott is a multinational diversified hospitality company."

    },
    "HLT": {
        "name": "Hilton Worldwide Holdings Inc.",
        "category": "Consumer Cyclical",
        "sector": "Hotels",
        "exchange": "NYSE",
        "description": "Hilton is a global hospitality company."
    },
    "DAL": {
        "name": "Delta Air Lines, Inc.",
        "category": "Consumer Cyclical",
        "sector": "Airlines",
        "exchange": "NYSE",
        "description": "Delta is a major American airline."
    },
    "UAL": {
        "name": "United Airlines Holdings",
        "category": "Consumer Cyclical",
        "sector": "Airlines",
        "exchange": "NASDAQ",
    },
    "AAL": {
        "name": "American Airlines Group",
        "category": "Consumer Cyclical",
        "sector": "Airlines",
        "exchange": "NASDAQ",
    },
    "LUV": {
        "name": "Southwest Airlines",
        "category": "Consumer Cyclical",
        "sector": "Airlines",
        "exchange": "NYSE",
    },
    "ALK": {
        "name": "Alaska Air Group",
        "category": "Consumer Cyclical",
        "sector": "Airlines",
        "exchange": "NYSE",
    },
    "JBLU": {
        "name": "JetBlue Airways",
        "category": "Consumer Cyclical",
        "sector": "Airlines",
        "exchange": "NASDAQ",
    },
    "ULCC": {
        "name": "Frontier Group Holdings",
        "category": "Consumer Cyclical",
        "sector": "Airlines",
        "exchange": "NASDAQ",
    },
    "ALGT": {
        "name": "Allegiant Travel",
        "category": "Consumer Cyclical",
        "sector": "Airlines",
        "exchange": "NASDAQ",
    },
    "SKYW": {
        "name": "SkyWest",
        "category": "Consumer Cyclical",
        "sector": "Airlines",
        "exchange": "NASDAQ",
    },
    "SNCY": {
        "name": "Sun Country Airlines",
        "category": "Consumer Cyclical",
        "sector": "Airlines",
        "exchange": "NASDAQ",
    }
}