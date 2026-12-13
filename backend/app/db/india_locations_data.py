"""Official India LGD-style States, Union Territories, and Districts dataset.

Covers all 28 States and 8 Union Territories of India with their numeric LGD
state codes, UT classification, and primary administrative districts.
"""

from typing import Any, Dict, List

INDIA_STATES_AND_UTS: List[Dict[str, Any]] = [
    # 28 States
    {
        "state_name": "Andhra Pradesh",
        "state_lgd_code": "28",
        "is_union_territory": False,
        "districts": [
            ("545", "Anantapur"), ("546", "Chittoor"), ("547", "East Godavari"),
            ("548", "Guntur"), ("549", "Krishna"), ("550", "Kurnool"),
            ("551", "Prakasam"), ("552", "Srikakulam"), ("553", "Visakhapatnam"),
            ("554", "Vizianagaram"), ("555", "West Godavari"), ("556", "YSR Kadapa"),
            ("751", "NTR"), ("752", "Tirupati"),
        ],
    },
    {
        "state_name": "Arunachal Pradesh",
        "state_lgd_code": "12",
        "is_union_territory": False,
        "districts": [
            ("245", "Changlang"), ("246", "East Kameng"), ("247", "East Siang"),
            ("248", "Lohit"), ("249", "Lower Subansiri"), ("250", "Papum Pare"),
            ("251", "Tawang"), ("252", "Tirap"), ("253", "West Kameng"),
            ("254", "West Siang"),
        ],
    },
    {
        "state_name": "Assam",
        "state_lgd_code": "18",
        "is_union_territory": False,
        "districts": [
            ("290", "Cachar"), ("291", "Dibrugarh"), ("292", "Jorhat"),
            ("293", "Kamrup"), ("294", "Kamrup Metropolitan"), ("295", "Nagaon"),
            ("296", "Nalbari"), ("297", "Sivasagar"), ("298", "Sonitpur"),
            ("299", "Tinsukia"), ("300", "Barpeta"),
        ],
    },
    {
        "state_name": "Bihar",
        "state_lgd_code": "10",
        "is_union_territory": False,
        "districts": [
            ("190", "Araria"), ("191", "Aurangabad"), ("192", "Begusarai"),
            ("193", "Bhagalpur"), ("194", "Darbhanga"), ("195", "Gaya"),
            ("196", "Muzaffarpur"), ("197", "Nalanda"), ("198", "Patna"),
            ("199", "Purnia"), ("200", "Rohtas"), ("201", "Saran"),
            ("202", "Vaishali"),
        ],
    },
    {
        "state_name": "Chhattisgarh",
        "state_lgd_code": "22",
        "is_union_territory": False,
        "districts": [
            ("374", "Bastar"), ("375", "Bilaspur"), ("376", "Dhamtari"),
            ("377", "Durg"), ("378", "Janjgir-Champa"), ("379", "Korba"),
            ("380", "Raigarh"), ("381", "Raipur"), ("382", "Rajnandgaon"),
            ("383", "Surguja"),
        ],
    },
    {
        "state_name": "Goa",
        "state_lgd_code": "30",
        "is_union_territory": False,
        "districts": [
            ("5510", "North Goa"), ("5511", "South Goa"),
        ],
    },
    {
        "state_name": "Gujarat",
        "state_lgd_code": "24",
        "is_union_territory": False,
        "districts": [
            ("438", "Ahmedabad"), ("439", "Anand"), ("440", "Bharuch"),
            ("441", "Bhavnagar"), ("442", "Gandhinagar"), ("443", "Jamnagar"),
            ("444", "Junagadh"), ("445", "Kachchh"), ("446", "Mehsana"),
            ("447", "Rajkot"), ("448", "Surat"), ("449", "Vadodara"),
            ("450", "Valsad"),
        ],
    },
    {
        "state_name": "Haryana",
        "state_lgd_code": "06",
        "is_union_territory": False,
        "districts": [
            ("58", "Ambala"), ("59", "Bhiwani"), ("60", "Faridabad"),
            ("61", "Gurugram"), ("62", "Hisar"), ("63", "Jhajjar"),
            ("64", "Karnal"), ("65", "Kurukshetra"), ("66", "Panchkula"),
            ("67", "Panipat"), ("68", "Rohtak"), ("69", "Sonipat"),
        ],
    },
    {
        "state_name": "Himachal Pradesh",
        "state_lgd_code": "02",
        "is_union_territory": False,
        "districts": [
            ("15", "Bilaspur"), ("16", "Chamba"), ("17", "Hamirpur"),
            ("18", "Kangra"), ("19", "Kullu"), ("20", "Mandi"),
            ("21", "Shimla"), ("22", "Sirmaur"), ("23", "Solan"),
            ("24", "Una"),
        ],
    },
    {
        "state_name": "Jharkhand",
        "state_lgd_code": "20",
        "is_union_territory": False,
        "districts": [
            ("322", "Bokaro"), ("323", "Deoghar"), ("324", "Dhanbad"),
            ("325", "Dumka"), ("326", "East Singhbhum"), ("327", "Giridih"),
            ("328", "Hazaribagh"), ("329", "Palamu"), ("330", "Ranchi"),
            ("331", "West Singhbhum"),
        ],
    },
    {
        "state_name": "Karnataka",
        "state_lgd_code": "29",
        "is_union_territory": False,
        "districts": [
            ("524", "Ballari"), ("525", "Belagavi"), ("526", "Bengaluru Rural"),
            ("527", "Bengaluru Urban"), ("528", "Dakshina Kannada"), ("529", "Davanagere"),
            ("530", "Dharwad"), ("531", "Kalaburagi"), ("532", "Mandya"),
            ("533", "Mysuru"), ("534", "Shivamogga"), ("535", "Tumakuru"),
            ("536", "Udupi"),
        ],
    },
    {
        "state_name": "Kerala",
        "state_lgd_code": "32",
        "is_union_territory": False,
        "districts": [
            ("5540", "Alappuzha"), ("5541", "Ernakulam"), ("5542", "Idukki"),
            ("5543", "Kannur"), ("5544", "Kasaragod"), ("5545", "Kollam"),
            ("5546", "Kottayam"), ("5547", "Kozhikode"), ("5548", "Malappuram"),
            ("5549", "Palakkad"), ("5550", "Pathanamthitta"), ("5551", "Thiruvananthapuram"),
            ("5552", "Thrissur"), ("5553", "Wayanad"),
        ],
    },
    {
        "state_name": "Madhya Pradesh",
        "state_lgd_code": "23",
        "is_union_territory": False,
        "districts": [
            ("392", "Bhopal"), ("393", "Chhindwara"), ("394", "Dewas"),
            ("395", "Gwalior"), ("396", "Indore"), ("397", "Jabalpur"),
            ("398", "Katni"), ("399", "Rewa"), ("400", "Sagar"),
            ("401", "Satna"), ("402", "Ujjain"), ("403", "Vidisha"),
        ],
    },
    {
        "state_name": "Maharashtra",
        "state_lgd_code": "27",
        "is_union_territory": False,
        "districts": [
            ("466", "Ahmednagar"), ("467", "Amravati"), ("468", "Chhatrapati Sambhajinagar"),
            ("469", "Jalgaon"), ("470", "Kolhapur"), ("471", "Mumbai City"),
            ("472", "Mumbai Suburban"), ("473", "Nagpur"), ("474", "Nashik"),
            ("475", "Pune"), ("476", "Raigad"), ("477", "Satara"),
            ("478", "Solapur"), ("479", "Thane"),
        ],
    },
    {
        "state_name": "Manipur",
        "state_lgd_code": "14",
        "is_union_territory": False,
        "districts": [
            ("2520", "Bishnupur"), ("2521", "Chandel"), ("2522", "Churachandpur"),
            ("2523", "Imphal East"), ("2524", "Imphal West"), ("2525", "Senapati"),
            ("2526", "Thoubal"), ("2527", "Ukhrul"),
        ],
    },
    {
        "state_name": "Meghalaya",
        "state_lgd_code": "17",
        "is_union_territory": False,
        "districts": [
            ("273", "East Garo Hills"), ("274", "East Jaintia Hills"),
            ("275", "East Khasi Hills"), ("276", "Ri Bhoi"),
            ("277", "West Garo Hills"), ("278", "West Khasi Hills"),
        ],
    },
    {
        "state_name": "Mizoram",
        "state_lgd_code": "15",
        "is_union_territory": False,
        "districts": [
            ("261", "Aizawl"), ("262", "Champhai"), ("263", "Kolasib"),
            ("264", "Lawngtlai"), ("265", "Lunglei"), ("266", "Serchhip"),
        ],
    },
    {
        "state_name": "Nagaland",
        "state_lgd_code": "13",
        "is_union_territory": False,
        "districts": [
            ("2440", "Dimapur"), ("2441", "Kiphire"), ("2442", "Kohima"),
            ("2443", "Mokokchung"), ("2444", "Mon"), ("2445", "Phek"),
            ("2446", "Tuensang"), ("2447", "Wokha"), ("2448", "Zunheboto"),
        ],
    },
    {
        "state_name": "Odisha",
        "state_lgd_code": "21",
        "is_union_territory": False,
        "districts": [
            ("344", "Balasore"), ("345", "Bhadrak"), ("346", "Cuttack"),
            ("347", "Ganjam"), ("348", "Jharsuguda"), ("349", "Kendrapara"),
            ("350", "Khordha"), ("351", "Koraput"), ("352", "Mayurbhanj"),
            ("353", "Puri"), ("354", "Sambalpur"), ("355", "Sundargarh"),
        ],
    },
    {
        "state_name": "Punjab",
        "state_lgd_code": "03",
        "is_union_territory": False,
        "districts": [
            ("27", "Amritsar"), ("28", "Bathinda"), ("29", "Faridkot"),
            ("30", "Ferozepur"), ("31", "Gurdaspur"), ("32", "Hoshiarpur"),
            ("33", "Jalandhar"), ("34", "Ludhiana"), ("35", "Moga"),
            ("36", "Pathankot"), ("37", "Patiala"), ("38", "SAS Nagar (Mohali)"),
        ],
    },
    {
        "state_name": "Rajasthan",
        "state_lgd_code": "08",
        "is_union_territory": False,
        "districts": [
            ("99", "Ajmer"), ("100", "Alwar"), ("101", "Banswara"),
            ("102", "Barmer"), ("103", "Bharatpur"), ("104", "Bhilwara"),
            ("105", "Bikaner"), ("106", "Jaipur"), ("107", "Jodhpur"),
            ("108", "Kota"), ("109", "Sikar"), ("110", "Udaipur"),
        ],
    },
    {
        "state_name": "Sikkim",
        "state_lgd_code": "11",
        "is_union_territory": False,
        "districts": [
            ("225", "Gangtok"), ("226", "Gyalshing"), ("227", "Mangan"),
            ("228", "Namchi"), ("229", "Pakyong"), ("230", "Soreng"),
        ],
    },
    {
        "state_name": "Tamil Nadu",
        "state_lgd_code": "33",
        "is_union_territory": False,
        "districts": [
            ("568", "Chengalpattu"), ("569", "Chennai"), ("570", "Coimbatore"),
            ("571", "Cuddalore"), ("572", "Erode"), ("573", "Kancheepuram"),
            ("574", "Kanyakumari"), ("575", "Madurai"), ("576", "Salem"),
            ("577", "Thanjavur"), ("578", "Tiruchirappalli"), ("579", "Tirunelveli"),
            ("580", "Vellore"),
        ],
    },
    {
        "state_name": "Telangana",
        "state_lgd_code": "36",
        "is_union_territory": False,
        "districts": [
            ("681", "Adilabad"), ("682", "Hyderabad"), ("683", "Karimnagar"),
            ("684", "Khammam"), ("685", "Mahabubnagar"), ("686", "Medchal-Malkajgiri"),
            ("687", "Nalgonda"), ("688", "Nizamabad"), ("689", "Rangareddy"),
            ("690", "Sangareddy"), ("691", "Warangal"),
        ],
    },
    {
        "state_name": "Tripura",
        "state_lgd_code": "16",
        "is_union_territory": False,
        "districts": [
            ("269", "Dhalai"), ("270", "Gomati"), ("271", "North Tripura"),
            ("272", "Sepahijala"), ("2730", "South Tripura"), ("2740", "West Tripura"),
        ],
    },
    {
        "state_name": "Uttar Pradesh",
        "state_lgd_code": "09",
        "is_union_territory": False,
        "districts": [
            ("118", "Agra"), ("119", "Aligarh"), ("120", "Ayodhya"),
            ("121", "Bareilly"), ("122", "Gautam Buddha Nagar"), ("123", "Ghaziabad"),
            ("124", "Gorakhpur"), ("125", "Jhansi"), ("126", "Kanpur Nagar"),
            ("127", "Lucknow"), ("128", "Mathura"), ("129", "Meerut"),
            ("130", "Moradabad"), ("131", "Prayagraj"), ("132", "Varanasi"),
        ],
    },
    {
        "state_name": "Uttarakhand",
        "state_lgd_code": "05",
        "is_union_territory": False,
        "districts": [
            ("45", "Almora"), ("46", "Chamoli"), ("47", "Dehradun"),
            ("48", "Haridwar"), ("49", "Nainital"), ("50", "Pauri Garhwal"),
            ("51", "Pithoragarh"), ("52", "Tehri Garhwal"), ("53", "Udham Singh Nagar"),
        ],
    },
    {
        "state_name": "West Bengal",
        "state_lgd_code": "19",
        "is_union_territory": False,
        "districts": [
            ("303", "Bankura"), ("304", "Birbhum"), ("305", "Darjeeling"),
            ("306", "Hooghly"), ("307", "Howrah"), ("308", "Jalpaiguri"),
            ("309", "Kolkata"), ("310", "Malda"), ("311", "Murshidabad"),
            ("312", "Nadia"), ("313", "North 24 Parganas"), ("314", "Paschim Bardhaman"),
            ("315", "Paschim Medinipur"), ("316", "Purba Bardhaman"), ("317", "South 24 Parganas"),
        ],
    },
    # 8 Union Territories
    {
        "state_name": "Andaman and Nicobar Islands",
        "state_lgd_code": "35",
        "is_union_territory": True,
        "districts": [
            ("602", "Nicobar"), ("603", "North and Middle Andaman"), ("604", "South Andaman"),
        ],
    },
    {
        "state_name": "Chandigarh",
        "state_lgd_code": "04",
        "is_union_territory": True,
        "districts": [
            ("44", "Chandigarh"),
        ],
    },
    {
        "state_name": "Dadra and Nagar Haveli and Daman and Diu",
        "state_lgd_code": "38",
        "is_union_territory": True,
        "districts": [
            ("463", "Dadra and Nagar Haveli"), ("464", "Daman"), ("465", "Diu"),
        ],
    },
    {
        "state_name": "Delhi",
        "state_lgd_code": "07",
        "is_union_territory": True,
        "districts": [
            ("77", "Central Delhi"), ("78", "East Delhi"), ("79", "New Delhi"),
            ("80", "North Delhi"), ("81", "North East Delhi"), ("82", "North West Delhi"),
            ("83", "Shahdara"), ("84", "South Delhi"), ("85", "South East Delhi"),
            ("86", "South West Delhi"), ("87", "West Delhi"),
        ],
    },
    {
        "state_name": "Jammu and Kashmir",
        "state_lgd_code": "01",
        "is_union_territory": True,
        "districts": [
            ("1", "Anantnag"), ("2", "Baramulla"), ("3", "Budgam"),
            ("4", "Jammu"), ("5", "Kathua"), ("6", "Pulwama"),
            ("7", "Srinagar"), ("8", "Udhampur"),
        ],
    },
    {
        "state_name": "Ladakh",
        "state_lgd_code": "37",
        "is_union_territory": True,
        "districts": [
            ("9", "Kargil"), ("10", "Leh"),
        ],
    },
    {
        "state_name": "Lakshadweep",
        "state_lgd_code": "31",
        "is_union_territory": True,
        "districts": [
            ("5530", "Lakshadweep"),
        ],
    },
    {
        "state_name": "Puducherry",
        "state_lgd_code": "34",
        "is_union_territory": True,
        "districts": [
            ("598", "Karaikal"), ("599", "Mahe"), ("600", "Puducherry"), ("601", "Yanam"),
        ],
    },
]

STATES_BY_NAME_LOWER = {s["state_name"].lower(): s for s in INDIA_STATES_AND_UTS}
STATE_ALIASES = {
    "nct of delhi": "Delhi",
    "new delhi": "Delhi",
    "orissa": "Odisha",
    "pondicherry": "Puducherry",
    "uttaranchal": "Uttarakhand",
    "daman and diu": "Dadra and Nagar Haveli and Daman and Diu",
    "dadra and nagar haveli": "Dadra and Nagar Haveli and Daman and Diu",
}


def resolve_state_entry(state_name_or_code: str):
    if not state_name_or_code:
        return None
    key = state_name_or_code.strip().lower()
    if key in STATE_ALIASES:
        key = STATE_ALIASES[key].lower()
    if key in STATES_BY_NAME_LOWER:
        return STATES_BY_NAME_LOWER[key]
    for s in INDIA_STATES_AND_UTS:
        if s["state_lgd_code"] == state_name_or_code.strip():
            return s
    return None
