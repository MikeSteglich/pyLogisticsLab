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

import sys
import math
import re
from simplification.cutil import simplify_coords



class Routing:
    def __init__(self, coords, conf=None):

        if conf:
            checkConfig(conf)
            self.__config = conf
        else:
            self.__config = readConf()

        self.__log = Logging(self.__config.get('logFile'),self.__config['logging'])
        self.__osmScheduler = Scheduler(self.__config, self.__log) 

        self.__maxNodesInRoute = self.__config['servers']['maxNodesInRoute']

        checkCoordinates(coords)
        self.__coordinates=transformCoords(coords)
        self.__nrOfNodes=len(coords)
        
        self.__isOrs=False
        self.__travelmode='car'
        self.__orsWayPoints=[]
        self.__route=[]
        self.__shifted={}

    def getRoute(self):
        if self.__isOrs and not (self.__travelmode=='foot' or self.__travelmode=='wheelchair'):
            if len(self.__route)<1000:
                return simplify_coords(self.__route, .0001)
            else:
                return simplify_coords(self.__route, .0006)
        else:
            return self.__route
    route = property(getRoute)

    def getShifted(self):
        """ points without a route that were replaced by a reachable point nearby:
            [{'index': i, 'coordinates': [lat, lon], 'shiftedTo': [lat, lon]}] """
        return [ {'index': i, 'coordinates': list(orig), 'shiftedTo': list(self.__coordinates[i][::-1])}
                 for i, orig in sorted(self.__shifted.items()) ]
    shifted = property(getShifted)


    def loadRoute(self, travelmode='car', details='simplified' ):
        
        msg='OK'

        nrOfSteps = math.ceil(self.__nrOfNodes/self.__maxNodesInRoute)
        self.__travelmode=travelmode
       
        if self.__travelmode not in ('car','bike','foot','wheelchair'):
            raise OsmException(f"Wrong travelmode {self.__travelmode} - 'car', 'bike', 'foot' or 'wheelchair' expected.", 400)
          
        if not self.__coordinates:
            raise OsmException("No coordinates available. Cannot generate distance or time matrix ")

        try:
            for step in range(nrOfSteps):
                self.__log.logging('getRoute',f'request {step+1} of {nrOfSteps}','start')

                if step == 0:
                    first = 0
                else:
                    first = step*self.__maxNodesInRoute-1
                last = min((step+1)*self.__maxNodesInRoute, self.__nrOfNodes)

                serverTyp, status, data = self.__requestRoute(first, last, details)

                if serverTyp=='osrm':
                    legs = data["routes"][0]["geometry"]["coordinates"]
                elif serverTyp=='ors':
                    legs= data['features'][0]['geometry']['coordinates']
                    tmpWayPoints=data['features'][0]['properties']['way_points']
                    if len(self.__orsWayPoints)>0:
                        lastWayPoint=self.__orsWayPoints[-1]
                        tmpWayPoints = list(map(lambda x: x + lastWayPoint, tmpWayPoints))
                    self.__orsWayPoints+=tmpWayPoints
                    self.__isOrs=True

                self.__route+=transformCoords(legs)

                self.__log.logging('getRoute',f'request {step+1} of {nrOfSteps}','done')

            if self.__shifted:
                msg='OK - unreachable points shifted'

            return status,msg

        except OsmException as e:
            raise OsmException(str(e), status_code=e.status_code)
        except:
            raise OsmException(f'Something went wrong while getting OSM routes: {str(sys.exc_info()[0])}')


    def __payload(self, coords, details):
        payload = {}
        payload['coordinates']=coords
        payload['travelmode']=self.__travelmode
        if details=='simplified':
            payload["geometry_simplify"]= "true"
        else:
            payload["geometry_simplify"]= "false"
        return payload


    def __errorMessage(self, serverTyp, data):
        if serverTyp=='osrm':
            return f"Something went wrong while getting OSM routes : {data['code'], data['message'] } "
        elif serverTyp=='ors':
            return f"Something went wrong while getting OSM routes : {data['error']['code'], data['error']['message'] } "
        return 'Failed'


    def __requestRoute(self, first, last, details):
        """ route through the coordinates first..last-1. If ORS finds no route between two
            points (error 2009 - a point snapped to a way that is cut off for the travelmode,
            e.g. a path with steps for a wheelchair), the unreachable point is moved to a
            reachable point nearby and the request is repeated """
        tries = 0
        while True:
            coords = self.__coordinates[first:last]
            serverTyp, status, data = self.__osmScheduler.openUrl(payload=self.__payload(coords, details), mode='routing')

            if not data:
                raise OsmException('Something went wrong while getting OSM routes ')
            if status==200:
                return serverTyp, status, data

            msg = self.__errorMessage(serverTyp, data)
            pair = self.__unroutablePair(serverTyp, data, len(coords))
            if pair is None or tries >= len(coords):
                raise OsmException(msg, status_code=status)

            tries += 1
            if not self.__shiftPoint(first+pair[0], first+pair[1], details):
                raise OsmException(msg, status_code=status)


    @staticmethod
    def __unroutablePair(serverTyp, data, nrOfCoords):
        """ 0-based indices (within the request) of the two points ORS found no route between """
        if serverTyp!='ors':
            return None
        try:
            error = data['error']
            if error['code'] != ORS_ROUTE_NOT_FOUND:
                return None
            m = re.search(r'between points (\d+) .*? and (\d+)', error['message'])
            if m:
                a, b = int(m.group(1))-1, int(m.group(2))-1
                if 0 <= a < nrOfCoords and 0 <= b < nrOfCoords and a != b:
                    return a, b
            if nrOfCoords == 2:
                return 0, 1
        except (KeyError, TypeError, ValueError):
            pass
        return None


    def __routable(self, a, b, details):
        """ True if there is a route between the coordinates a and b ([lon, lat]) """
        try:
            serverTyp, status, data = self.__osmScheduler.openUrl(payload=self.__payload([a, b], details), mode='routing')
        except OsmException:
            return False
        return status==200 and bool(data)


    def __shiftPoint(self, i, j, details):
        """ moves the unreachable one of the points i and j (indices in the coordinates)
            to the nearest reachable point - first point j, then point i; per radius the
            directions towards the other point first. False if nothing reachable was found """
        for moved, other in ((j, i), (i, j)):
            if moved in self.__shifted:
                continue
            lon, lat = self.__coordinates[moved]
            oLon, oLat = self.__coordinates[other]
            for candidate in shiftCandidates(lat, lon, oLat, oLon):
                cand = [candidate[1], candidate[0]]
                pair = [self.__coordinates[other], cand] if moved > other else [cand, self.__coordinates[other]]
                if self.__routable(pair[0], pair[1], details):
                    self.__shifted[moved] = (lat, lon)
                    self.__coordinates[moved] = cand
                    self.__log.logging('getRoute', f'point {moved} ({lat};{lon}) unreachable', f'shifted to ({candidate[0]:.6f};{candidate[1]:.6f})')
                    return True
        return False


# ORS: "Route could not be found" - both points were snapped to a way, but not connected
ORS_ROUTE_NOT_FOUND = 2009

# distances in meters and number of directions for the search of a reachable point
SHIFT_RADII = (10, 20, 35, 50)
SHIFT_DIRECTIONS = 8


def shiftCandidates(lat, lon, towardsLat, towardsLon, radii=SHIFT_RADII, directions=SHIFT_DIRECTIONS):
    """ points around (lat, lon): per radius (nearest first) the given number of directions,
        beginning with the direction towards (towardsLat, towardsLon) and alternating
        to both sides of it """
    mPerDegLat = 111320.0
    mPerDegLon = 111320.0*math.cos(math.radians(lat))
    dx = (towardsLon-lon)*mPerDegLon
    dy = (towardsLat-lat)*mPerDegLat
    start = math.atan2(dy, dx) if (dx or dy) else 0.0
    step = 2*math.pi/directions
    order = [0]
    for k in range(1, directions//2+1):
        order.append(k)
        if k != directions-k:
            order.append(-k)
    for r in radii:
        for k in order:
            angle = start + k*step
            yield (lat + r*math.sin(angle)/mPerDegLat, lon + r*math.cos(angle)/mPerDegLon)
