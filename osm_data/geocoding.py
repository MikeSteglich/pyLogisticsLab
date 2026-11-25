#***********************************************************************
 #  This code is part of pyLogisticsLab
 #
 #  Mike Steglich - Technical University of Applied Sciences
 #  Wildau, Germany
 #
 #  pyLogisticsLab is a project of the Technical University of
 #  Applied Sciences Wildau
 #
 #  pyLogisticsLab is free software; you can redistribute it and/or modify it
 #  under the terms of the GNU Lesser General Public License as published by
 #  the Free Software Foundation; either version 3 of the License, or
 #  (at your option) any later version.
 #
 #  pyLogisticsLab is distributed in the hope that it will be useful, but WITHOUT
 #  ANY WARRANTY; without even the implied warranty of MERCHANTABILITY
 #  or FITNESS FOR A PARTICULAR PURPOSE. See the GNU Lesser General Public
 #  License for more details.
 #
 #  You should have received a copy of the GNU Lesser General Public License
 #  along with this program; if not, see <http://www.gnu.org/licenses/>.
 #
 #**********************************************************************

from .exception import *
from .config import *
from .logging import *
from .scheduler import *
from .tools import *

import difflib
import re
import sys


#*************** order of the hits ************************************************

def _words(text):
    """ words of an address in lower case - ß as ss, an abbreviated street (Hauptstr.) written out """
    words = re.split(r'[^0-9a-zäöüéèàçñ]+', str(text or '').lower().replace('ß', 'ss'))
    return [ w + 'asse' if w.endswith('str') else w for w in words if w ]


def _similar(a, b):
    """ similarity of two words 0..1 - numbers and short words (de, an, der) only if equal, below 0.75 none; a typing
        error keeps the beginning of the word (Haupstraße - Hauptstraße), other beginnings are other words: the
        Störstraße is not the "straße" of the Friedrich-Plate-Straße
    """
    if a == b:
        return 1.0
    if a.isdigit() or b.isdigit() or min(len(a), len(b)) < 4 or a[:3] != b[:3]:
        return 0.0
    r = difflib.SequenceMatcher(None, a, b).ratio()
    return r if r >= 0.75 else 0.0


def addressScore(query, hit):
    """ how well a hit fits the address searched: the part of the words of the address found in the hit (0..1) - a
        typing error (Haupstraße) still fits Hauptstraße, but not Triftweg; words of the hit that are not in the
        address do not count, they would only prefer hits in places with short names over those near the others
    """
    q = _words(query)
    h = _words(' '.join(str(hit.get(k) or '') for k in ('name', 'street', 'postcode', 'city', '_district', 'country', 'countrycode')))
    if not q or not h:
        return 0.0
    return sum(max(_similar(w, x) for x in h) for w in q) / len(q)


def extraWords(query, hit):
    """ words of the name and the street of a hit that are not in the address searched - for "Amberg, 92224" the
        place Amberg (none) before the JVA Amberg in the Georg-Hilbenz-Straße (4)
    """
    name, street = _extraWords(query, hit)
    return name + street


def _extraWords(query, hit):
    """ (words of the name, words of the street) of a hit that are not in the address searched """
    q = _words(query)
    other = lambda k: sum(1 for x in _words(hit.get(k)) if not any(_similar(w, x) for w in q))
    return other('name'), other('street')


def _namesStreet(query, hit):
    """ the address names the street of the hit - a word of its street (not the house number) in the address that is
        not the place of the hit: "Lanke, 16348" does not name the Lanker Dorfstraße in Lanke
    """
    place = _words(' '.join(str(hit.get(k) or '') for k in ('name', 'city', '_district')))
    q = [ w for w in _words(query) if w not in place ]
    return any(not x.isdigit() and any(_similar(w, x) for w in q) for x in _words(hit.get('street')))


# features named after a place that are no destination: the motorway exit "Lanke" is not the village Lanke
_NO_DESTINATION = ('motorway_junction', 'services', 'rest_area')


def _orderKey(query, hit):
    """ the fit to the address, then: no motorway exit, the fewest other words, a place (village, town) before other
        features - of an address without the street of the hit only the words of the name count: for
        "Königs Wusterhausen, 15711" the station Königs Wusterhausen in the centre before the part Deutsch Wusterhausen
        3 km away, for "Lanke, 16348" the castle Schloss Lanke (first hit of photon) before the lake Krumme Lanke and
        not the motorway exit Lanke 1.5 km outside; then the order of the server
    """
    name, street = _extraWords(query, hit)
    others = name + street if _namesStreet(query, hit) else name
    return (-round(addressScore(query, hit), 3), hit.get('_osmValue') in _NO_DESTINATION, others,
            not hit.get('_place'))


def orderHits(query, hits):
    """ the hits that fit the address best first, of equal ones those with the fewest other words in the name and the
        street (the place itself before the buildings in it) - then in the order of the server (relevance, location)
    """
    keys = [ _orderKey(query, h) for h in hits ]
    return [ h for _, h in sorted(enumerate(hits), key=lambda e: keys[e[0]]) ]


class Geocoding:
    def __init__(self, conf=None):

        if conf:
            checkConfig(conf)
            self.__config = conf
        else:
            self.__config = readConf()

        self.__log = Logging(self.__config.get('logFile'),self.__config['logging'])
        self.__osmScheduler = Scheduler(self.__config, self.__log) 

        self.__addresses=[]
        self.__coordinates=[]
        self.__hits=[]

        self.__results=[]


    def getaddress(self):
        return self.__getaddressList[0]
    address = property(getaddress)

    def getaddressList(self):
        self.__addresses=[]
        for r in self.__results:
            tmpaddr=[]
            tmpaddr.append(r['coordinates'][0])
            tmpaddr.append(r['coordinates'][1])
            tmpaddr.append(r['name'])
            tmpaddr.append(r['city'])
            tmpaddr.append(r['postcode'])
            tmpaddr.append(r['street'])
            tmpaddr.append(r['country'])
            tmpaddr.append(r['countrycode'])

            self.__addresses.append(tmpaddr)
        return self.__addresses
    addresses = property(getaddressList)

    def getCoordinates(self):
        """ (lat, lon) of the first hit of every address, None if there is no hit """
        return self.__coordinates
    coordinates = property(getCoordinates)

    def getHits(self):
        """ hits of every address (list of results with coordinates, name, city, ...), empty if there is no hit """
        return self.__hits
    hits = property(getHits)
        
    def getResults(self):
        return self.__results
    results = property(getResults)




    def loadCoordinates(self, addresses, limit=1, countrycodes=None, near=None):
        """ coordinates of the addresses - limit: hits per address, countrycodes: e.g. ['DE'], near: [lat, lon]
            prefers hits near this location (photon: location bias, nominatim: viewbox) - the relevance stays
        """
        msg='OK'
        self.__coordinates=[]
        self.__hits=[]
        adrList=checkStrList(addresses)
        if near is not None:
            checkSingleCoordinates(near)
        countrycodes = [ c.lower() for c in countrycodes ] if countrycodes else None
        # more hits than needed: they are filtered (country) and ordered by how well they fit the address - the first
        # hit of the server can be another house of the place if the street has a typing error
        fetch = min(10, max(limit * 3, 5))

        try:
            self.__log.logging('getCoordinates',f'number of requests:  {len(adrList)}','start')
            for adr in adrList:
                
                params = {'q' : adr, 'limit': str(fetch) }
                if countrycodes:
                    params['_countrycodes'] = ','.join(countrycodes)
                if near is not None:
                    params['_near'] = list(near)
                           
                serverTyp, status, data = self.__osmScheduler.openUrl(params=params, mode='geoCoords')
                
                if status!=200:
                    msg='Failed'
                    if serverTyp=='photon':
                        msg=f"Something went wrong while getting OSM routes : {status, data['message'] } "
                    elif serverTyp=='nominatim':
                        msg=f"Something went wrong while getting OSM routes : {data['error']['code'], data['error']['message'] } "
                    raise OsmException(msg, status_code=status) 
                else:
                    self.__results=[]
                    self.__parseResults(serverTyp, data)
                    hits = self.__results
                    # photon has no country filter - it is done here
                    if countrycodes:
                        hits = [ h for h in hits if h['countrycode'].lower() in countrycodes ]
                    hits = orderHits(adr, hits)[:limit]
                    for h in hits:
                        h.pop('_district', None)
                        h.pop('_osmValue', None)
                        h.pop('_place', None)
                    self.__hits.append(hits)
                    # no hit: None - (0, 0) would be a valid location in the Atlantic
                    self.__coordinates.append(tuple(hits[0]['coordinates']) if hits else None)

            self.__results=[]
            self.__log.logging('getCoordinates',f'number of requests:  {len(adrList)}','done')  

            return status,msg

        except OsmException as e:
            raise OsmException(str(e),status_code=e.status_code)
        except:
            raise OsmException(f'Something went wrong while getting OSM coordinates: {str(sys.exc_info()[0])}')
   
    def __setResultDefault(self):
        result={}
        result['coordinates'] = (0,0)
        result['name'] = ''
        result['city']=''
        result['postcode']=''
        result['street']=''
        result['addresstype']=''
        result['country']=''
        result['countrycode'] = ''
        result['server'] = ''
        return result
    

    def __dropDistrict(self):
        for r in self.__results:
            r.pop('_district', None)
            r.pop('_osmValue', None)
            r.pop('_place', None)

    def __parseResults(self,serverTyp, data):
        if serverTyp=='photon':
            if data:
                if data['features']:
                    for e in data['features']:
                        result=self.__setResultDefault()
                        coords = e['geometry']['coordinates']
                        result['coordinates'] = ( coords[1],coords[0])
                        result['server'] = 'photon'
           
                        if 'name' in e['properties']: 
                            result['name'] = e['properties']['name']
                        else:
                            result['name'] = ''

                        if 'city' in e['properties']: 
                            result['city']=e['properties']['city']
                        else:
                            result['city']=''

                        if 'postcode' in e['properties']: 
                            result['postcode']=e['properties']['postcode']
                        else:
                            result['postcode']=''

                        if 'street' in e['properties']:
                            if 'housenumber' in e['properties']:
                                result['street'] = e['properties']['street'] +' ' +e['properties']['housenumber']
                            else:
                                result['street'] = e['properties']['street']
                        else:
                            result['street']=''

                        if 'osm_key' in e['properties']:
                            result['addresstype']= e['properties']['osm_key']
                        else:
                            result['addresstype']=''

                        result['country']=e['properties'].get('country', '')
                        result['countrycode'] = e['properties'].get('countrycode', '')
                        # the part of the town (Wensickendorf in Oranienburg) - only for the order of the hits
                        result['_district'] = ' '.join(e['properties'].get(k, '') for k in ('district', 'locality'))
                        # the kind of feature (village, motorway_junction) - only for the order of the hits
                        result['_osmValue'] = e['properties'].get('osm_value', '')
                        result['_place'] = e['properties'].get('osm_key') == 'place'

                        self.__results.append(result)

        elif serverTyp=='nominatim':
            if data:

                if 'error' not in data:
                    if isinstance(data,dict):
                        data=[data]
                    for e in data:
                   
                        result=self.__setResultDefault()

                        lat = float(e['lat'])        # nominatim sends strings
                        lon = float(e['lon'])
                        result['coordinates'] = (lat,lon)  
                        result['server'] = 'nominatim'
                        
                        result['name'] = e['name']

                        if 'village' in e['address']:
                            result['city']=e['address']['village']+','
                        else:
                            result['city']=''
                        if 'city' in  e['address']:
                            result['city']+=e['address']['city']

                        if 'postcode' in e['address']:
                            result['postcode']=e['address']['postcode']
                        else:
                            result['postcode']=''
                            
                        if 'road' in e['address']:
                            if 'housenumber' in e['address']:
                                result['street'] = e['address']['road'] +' ' +e['address']['housenumber']
                            else:
                                result['street'] = e['address']['road']
                        else: 
                            result['street'] = ''

                        result['country']=e['address'].get('country', '')
                        result['countrycode'] = e['address'].get('country_code', '')

                        result['addresstype'] = e['addresstype']
                        result['_osmValue'] = e.get('type', '')
                        result['_place'] = e.get('category') == 'place'

                        self.__results.append(result)

    def search(self, address):
        
        msg='OK'
        self.__results=[]
    
        if not isinstance(address, str):
            raise OsmException(f'Something went wrong while getting OSM coordinates: no address given')
       
        try:
            self.__log.logging('search',f' for address:  {address}','start')
            
            params = {'q' : address }
                           
            serverTyp, status, data = self.__osmScheduler.openUrl(params=params, mode='geoSearch')
                
            if status!=200:
                msg='Failed'
                if serverTyp=='photon':
                    msg=f"Something went wrong while searching OSM data : {status, data['message'] } "
                elif serverTyp=='nominatim':
                    msg=f"Something went wrong while searching OSM data : {data['error']['code'], data['error']['message'] } "
                raise OsmException(msg) 
            else:
               self.__parseResults(serverTyp,data)
               self.__results = orderHits(address, self.__results)
               self.__dropDistrict()
                                          
            self.__log.logging('search',f' for address:  {address}','done')

            return status,msg

        except OsmException as e:
            raise OsmException(str(e))
        except:
            raise OsmException(f'Something went wrong while searching OSM data: {str(sys.exc_info()[0])}')


    def reverse(self, coordinates):

        checkSingleCoordinates(coordinates)
        
        msg='OK'
        self.__results=[]
          
        try:
            self.__log.logging('reverse',f' for coordinates:  {coordinates}','start')
            
            params = {  'lat' : coordinates[0],
                        'lon' : coordinates[1]
                     }
                           
            serverTyp, status, data = self.__osmScheduler.openUrl(params=params, mode='geoReverse')
                
            if status!=200:
                msg='Failed'
                if serverTyp=='photon':
                    msg=f"Something went wrong while reverse searching OSM data : {status, data['message'] } "
                elif serverTyp=='nominatim':
                    msg=f"Something went wrong while reverse searching OSM data : {data['error']['code'], data['error']['message'] } "
                raise OsmException(msg) 
            else:
               self.__parseResults(serverTyp,data)
               self.__dropDistrict()
                                          
            self.__log.logging('reverse',f' for coordinates:  {coordinates}','done')

            return status,msg

        except OsmException as e:
            raise OsmException(str(e))
        except:
            raise OsmException(f'Something went wrong while reverse searching OSM data: {str(sys.exc_info()[0])}')
