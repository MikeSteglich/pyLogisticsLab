""" order of the geocoding hits (osm_data/geocoding.py) without OSM servers

    python tests/coreTests/checkGeocodingOrder.py

    the hit that fits the address best comes first - a typing error in the street (Haupstraße) must not lead to
    another house of the place that photon puts first; equal hits keep the order of the server
"""

import sys

from osm_data.geocoding import addressScore, orderHits


nrOfErrors = 0

def check(name, isOk, info=''):
    global nrOfErrors
    if not isOk:
        nrOfErrors += 1
    print(f"{'ok    ' if isOk else 'FAILED'} {name} {info}")


def hit(street, city='Oranienburg', postcode='16515', district='Wensickendorf', name=''):
    return {'name': name, 'street': street, 'postcode': postcode, 'city': city, '_district': district}


# photon: the first hit of 'Wensickendorf, 16515, Haupstraße 9' is Triftweg 9
hits = [hit('Triftweg 9'), hit('Hauptstraße 9'), hit('Kastanienallee 9')]
first = orderHits('Wensickendorf, 16515, Haupstraße 9', hits)[0]
check('typing error in the street', first['street'] == 'Hauptstraße 9', first['street'])

first = orderHits('Hauptstr. 9, 16515 Wensickendorf', [hit('Hauptstraße 19'), hit('Hauptstraße 9')])[0]
check('abbreviated street and house number', first['street'] == 'Hauptstraße 9', first['street'])

# equal hits: the order of the server (relevance, near the other nodes)
hits = [hit('Hauptstraße 9', 'Wildau', '15745', ''), hit('Hauptstraße 9', 'Berlin', '10115', 'Mitte')]
check('equal hits keep their order', orderHits('Hauptstraße 9', hits) == hits)

hits = [{'name': 'Berlin', 'city': ''}, hit('Berliner Straße 1', 'Berlin', '10115', '')]
check('a place stays before a street named after it', orderHits('Berlin', hits) == hits)

# short words only if equal: DE is not 'der' of An der Lützen (photon puts the town first)
hits = [{'name': 'Lützen', 'postcode': '06686'}, {'name': 'An der Lützen', 'postcode': '53639', 'city': 'Königswinter'}]
first = orderHits('Lützen, DE', hits)[0]
check('short words', first['name'] == 'Lützen', first['name'])

# all hits contain the place and the postcode: the place itself before the buildings in it (photon: JVA first)
hits = [{'name': 'JVA Amberg', 'street': 'Georg-Hilbenz-Straße', 'postcode': '92224', 'city': 'Amberg'},
        {'name': 'Amberg', 'street': 'An den Gleisen', 'postcode': '92224', 'city': 'Amberg'},
        {'name': 'Amberg', 'street': '', 'postcode': '92224', 'city': '', '_place': True}]
first = orderHits('Amberg, 92224', hits)[0]
check('the place before the buildings in it', first['street'] == '', first)

# a place and a postcode without a street: the words of the name count before those of the street - photon has no hit
# of the town itself; the station in its centre before the part 3 km away (a house number would count as other word)
hits = [{'name': 'Deutsch Wusterhausen', 'street': '', 'postcode': '15711', 'city': 'Königs Wusterhausen'},
        {'name': 'Binnenhafen Königs Wusterhausen', 'street': '', 'postcode': '15711', 'city': 'Königs Wusterhausen'},
        {'name': 'Königs Wusterhausen', 'street': 'Bahnhofsvorplatz 5', 'postcode': '15711', 'city': 'Königs Wusterhausen'}]
first = orderHits('Königs Wusterhausen, 15711', hits)[0]
check('without a street: the name first', first['street'] == 'Bahnhofsvorplatz 5', first['name'])

# with the street of the hit in the address its words count as before
hits = [hit('Hauptstraße 9', name='Bäckerei Schulz'), hit('Hauptstraße 9', name='Wensickendorf')]
first = orderHits('Hauptstraße 9, Wensickendorf', hits)[0]
check('with the street: name and street together', first['name'] == 'Wensickendorf', first['name'])

# the address itself before a shop at the address
hits = [hit('Hauptstraße 9', name='Bäckerei Schulz'), hit('Hauptstraße 9')]
first = orderHits('Hauptstraße 9, Wensickendorf', hits)[0]
check('the address before a shop there', first['name'] == '', first['name'])

# a place and a postcode without a street: the first hit of photon (TH Wildau server: no hit of the village) before the
# lake Krumme Lanke and the motorway exit named Lanke 1.5 km outside the village
hits = [{'name': 'Schloss Lanke', 'street': 'Lanker Dorfstraße 10', 'postcode': '16348', 'city': 'Wandlitz', '_district': 'Lanke'},
        {'name': 'Krumme Lanke', 'street': '', 'postcode': '16348', 'city': 'Wandlitz', '_district': 'Lanke'},
        {'name': 'Lanker Dorfkirche', 'street': 'Baggerberg 1', 'postcode': '16348', 'city': 'Wandlitz', '_district': 'Lanke'},
        {'name': 'Lanke', 'street': '', 'postcode': '16348', 'city': 'Wandlitz', '_district': 'Lanke', '_osmValue': 'motorway_junction'}]
first = orderHits('Lanke, 16348', hits)[0]
check('not the motorway exit', first['name'] == 'Schloss Lanke', first['name'])

# the village itself (komoot) before all of them
hits.insert(2, {'name': 'Lanke', 'street': '', 'postcode': '16348', 'city': 'Wandlitz', '_place': True})
first = orderHits('Lanke, 16348', hits)[0]
check('the village', first.get('_place') is True, first['name'])

# another street that ends like the street of the address: photon puts Plate first, the EDEKA in Barnstorf has
# Edeka, Plate and the 2 in its name and street, but the Störstraße is not the "straße" of the Friedrich-Plate-Straße
hits = [{'name': '', 'street': 'Störstraße 2', 'postcode': '19086', 'city': 'Plate', '_district': 'Peckatel'},
        {'name': 'Konsum', 'street': 'Störstraße 2', 'postcode': '19086', 'city': 'Plate', '_district': 'Peckatel'},
        {'name': 'EDEKA Kruber', 'street': 'Friedrich-Plate-Straße 2', 'postcode': '49406', 'city': 'Barnstorf', '_district': 'Barnstorf'}]
first = orderHits('Edeka, Plate, Störstraße 2, Germany', hits)[0]
check('not another street with the same ending', first['city'] == 'Plate', first['city'])

check('score of the exact address', addressScore('Hauptstraße 9, Wensickendorf', hit('Hauptstraße 9')) == 1.0)
check('no words', addressScore('', hit('Hauptstraße 9')) == 0.0)

print(f'{nrOfErrors} errors')
sys.exit(1 if nrOfErrors else 0)
