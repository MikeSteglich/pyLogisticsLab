""" test of the routing fallback (osm_data/routing.py) without OSM servers

    python tests/coreTests/checkRouteShift.py

    The scheduler is replaced by a fake ORS: points closer than 15 m to a blocked point lie on a way
    that is cut off for the travelmode - ORS answers with error 2009 "Route could not be found".
    Routing moves such a point to a reachable point nearby and reports it under 'shifted'.
"""

import math

import osm_data.routing as routing
from osm_data.exception import OsmException


nrOfErrors = 0

def check(name, isOk, info=''):
    global nrOfErrors
    if not isOk:
        nrOfErrors += 1
    print(f"{'ok    ' if isOk else 'FAILED'} {name} {info}")


def meters(a, b):
    """ distance of two [lat, lon] in meters """
    return math.hypot((a[0]-b[0])*111320, (a[1]-b[1])*111320*math.cos(math.radians(a[0])))


#*************** fakes ************************************************
blocked = []        # [lat, lon] of points without a route
blockRadius = [15]  # meters around a blocked point
requests = []       # coordinates of every request

class FakeScheduler:
    def __init__(self, conf, log):
        pass

    def openUrl(self, payload={}, params={}, mode='routing'):
        coords = payload['coordinates']            # [lon, lat]
        requests.append(coords)
        for i, (lon, lat) in enumerate(coords):
            if any(meters([lat, lon], b) < blockRadius[0] for b in blocked):
                j = i-1 if i > 0 else i+1
                a, b = sorted((i, j))
                return 'ors', 404, {'error': {'code': 2009, 'message':
                    f'Route could not be found - Unable to find a route between points {a+1} '
                    f'({coords[a][0]} {coords[a][1]}) and {b+1} ({coords[b][0]} {coords[b][1]}).'}}
        return 'ors', 200, {'features': [{'geometry': {'coordinates': coords},
                                          'properties': {'way_points': list(range(len(coords)))}}]}

class FakeLogging:
    def __init__(self, *args):
        pass
    def logging(self, *args):
        pass

routing.Scheduler = FakeScheduler
routing.Logging = FakeLogging

def conf(maxNodes=50):
    return {'logging': False, 'servers': {'maxNodesInRoute': maxNodes}}


alpaka = [52.82278304850021, 13.782922625541689]
lion = [52.8222814044368, 13.78247603774071]
tiger = [52.822058134497816, 13.784223496913912]


#*************** reachable points: no change **************************
blocked[:] = []
requests.clear()
r = routing.Routing([alpaka, lion], conf())
status, msg = r.loadRoute(travelmode='wheelchair', details='full')
check('reachable: status 200', status == 200, status)
check('reachable: one request', len(requests) == 1, len(requests))
check('reachable: nothing shifted', r.shifted == [], r.shifted)
check('reachable: route ends at the lion', list(r.route[-1]) == lion, r.route[-1])


#*************** unreachable destination ******************************
blocked[:] = [lion]
requests.clear()
r = routing.Routing([alpaka, lion], conf())
status, msg = r.loadRoute(travelmode='wheelchair', details='full')
shifted = r.shifted
check('destination: status 200', status == 200, status)
check('destination: message', 'shifted' in msg, msg)
check('destination: one point shifted', len(shifted) == 1 and shifted[0]['index'] == 1, shifted)
if shifted:
    to = shifted[0]['shiftedTo']
    check('destination: original coordinates', shifted[0]['coordinates'] == lion, shifted[0]['coordinates'])
    check('destination: shifted 15 to 25 m', 15 <= meters(to, lion) <= 25, f'{meters(to, lion):.1f} m')
    check('destination: towards the alpaca', meters(to, alpaka) < meters(lion, alpaka),
          f'{meters(to, alpaka):.1f} < {meters(lion, alpaka):.1f} m')
    check('destination: route ends at the shifted point', list(r.route[-1]) == to, r.route[-1])
    check('destination: start unchanged', list(r.route[0]) == alpaka, r.route[0])


#*************** unreachable start ************************************
blocked[:] = [alpaka]
r = routing.Routing([alpaka, lion], conf())
status, msg = r.loadRoute(travelmode='foot', details='full')
check('start: shifted point 0', [s['index'] for s in r.shifted] == [0], r.shifted)


#*************** point in the middle, several requests ****************
blocked[:] = [lion]
coords = [alpaka, lion, tiger, alpaka, tiger]
r = routing.Routing(coords, conf(maxNodes=2))
status, msg = r.loadRoute(travelmode='wheelchair', details='full')
check('middle: status 200', status == 200, status)
check('middle: shifted point 1 once', [s['index'] for s in r.shifted] == [1], r.shifted)
if r.shifted:
    to = r.shifted[0]['shiftedTo']
    route = [list(p) for p in r.route]
    check('middle: route through the shifted point', to in route, route)
    check('middle: lion not in the route', lion not in route)


#*************** nothing reachable nearby *****************************
blocked[:] = [lion]
blockRadius[0] = 60
requests.clear()
try:
    r = routing.Routing([alpaka, lion], conf())
    r.loadRoute(travelmode='wheelchair', details='full')
    check('nothing nearby: error', False, 'no exception')
except OsmException as e:
    check('nothing nearby: error 2009', '2009' in str(e), str(e)[:80])
check('nothing nearby: limited number of requests', len(requests) <= 1 + 2*4*8, len(requests))
blockRadius[0] = 15


#*************** candidates *******************************************
cands = list(routing.shiftCandidates(lion[0], lion[1], alpaka[0], alpaka[1]))
check('candidates: 4 radii x 8 directions', len(cands) == 32, len(cands))
check('candidates: first 10 m towards the alpaca',
      abs(meters(cands[0], lion) - 10) < 0.5 and meters(cands[0], alpaka) < meters(lion, alpaka) - 9.5,
      f'{meters(cands[0], lion):.1f} m')
check('candidates: radii ascending', all(meters(cands[k], lion) <= meters(cands[k+1], lion) + 0.5 for k in range(31)))


print(f'\n{nrOfErrors} errors')
raise SystemExit(1 if nrOfErrors else 0)
