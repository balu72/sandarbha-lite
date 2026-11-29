"""
Sandarbha Spatial Service
=========================

Handles Dimension 2 (Spatial Context).
Provides distance calculations, proximity searches, and spatial reasoning helpers.
"""

import math
import logging
from typing import Any, Dict, List, Optional, Tuple
from ..infrastructure.client import FusekiClient

logger = logging.getLogger(__name__)

class SpatialService:
    """
    Service for distance-aware graph operations.
    """
    
    def __init__(self, client: Optional[FusekiClient] = None):
        self.client = client
        self.config = client.config if client else None

    @staticmethod
    def haversine_distance(coord1: Tuple[float, float], coord2: Tuple[float, float]) -> float:
        """
        Calculate the great circle distance between two points 
        on the earth (specified in decimal degrees).
        Returns distance in kilometers.
        """
        lat1, lon1 = coord1
        lat2, lon2 = coord2

        # Convert decimal degrees to radians 
        lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])

        # Haversine formula 
        dlon = lon2 - lon1 
        dlat = lat2 - lat1 
        a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
        c = 2 * math.asin(math.sqrt(a)) 
        r = 6371 # Radius of earth in kilometers. Use 3956 for miles
        return round(c * r, 2)

    def find_nearby_entities(self, lat: float, lon: float, radius_km: float = 10.0, limit: int = 50) -> List[Dict[str, Any]]:
        """
        Find entities near a specific coordinate.
        Note: Since standard Fuseki doesn't always have GeoSPARQL enabled index-side,
        this performs a bounding box query and then post-filters with Haversine.
        """
        # Roughly 1 degree of lat/lon is ~111km
        lat_delta = radius_km / 111.0
        lon_delta = radius_km / (111.0 * math.cos(math.radians(lat)))
        
        query = f"""
            SELECT ?e ?name ?lat ?lon ?type
            WHERE {{
                ?e sa:latitude ?lat ;
                   sa:longitude ?lon .
                OPTIONAL {{ ?e sa:name ?name }}
                OPTIONAL {{ ?e sa:entityType ?type }}
                
                FILTER (?lat >= {lat - lat_delta} && ?lat <= {lat + lat_delta})
                FILTER (?lon >= {lon - lon_delta} && ?lon <= {lon + lon_delta})
            }}
            LIMIT {limit}
        """
        
        results = self.client.query(query)
        entities = []
        center = (lat, lon)
        
        for b in results.get('results', {}).get('bindings', []):
            e_lat = float(b['lat']['value'])
            e_lon = float(b['lon']['value'])
            dist = self.haversine_distance(center, (e_lat, e_lon))
            
            if dist <= radius_km:
                entities.append({
                    'uri': b['e']['value'],
                    'name': b.get('name', {}).get('value', 'Unknown'),
                    'type': b.get('type', {}).get('value', 'Entity'),
                    'distance_km': dist,
                    'coordinates': {'lat': e_lat, 'lon': e_lon}
                })
                
        # Sort by distance
        entities.sort(key=lambda x: x['distance_km'])
        return entities

    def get_spatial_context_for_llm(self, entity_uris: List[str], reference_lat: Optional[float] = None, reference_lon: Optional[float] = None) -> str:
        """
        Generates a text summary of spatial relationships for the reasoning engine.
        """
        if not entity_uris: return ""
        
        # 1. Fetch spatial data for these entities
        uri_list = " ".join([f"<{uri}>" for uri in entity_uris])
        query = f"""
            SELECT ?e ?name ?lat ?lon ?locName ?address
            WHERE {{
                ?e sa:latitude ?lat ;
                   sa:longitude ?lon .
                VALUES ?e {{ {uri_list} }}
                OPTIONAL {{ ?e sa:name ?name }}
                OPTIONAL {{ ?e sa:locationName ?locName }}
                OPTIONAL {{ ?e sa:address ?address }}
            }}
        """
        results = self.client.query(query)
        bindings = results.get('results', {}).get('bindings', [])
        
        if not bindings: return "No precise spatial data found."
        
        lines = ["SPATIAL CONTEXT:"]
        for b in bindings:
            name = b.get('name', {}).get('value', 'Entity')
            lat = b['lat']['value']
            lon = b['lon']['value']
            loc = b.get('locName', {}).get('value', 'Unknown location')
            
            line = f"- {name} is located at {loc} ({lat}, {lon})"
            
            if reference_lat is not None and reference_lon is not None:
                dist = self.haversine_distance((reference_lat, reference_lon), (float(lat), float(lon)))
                line += f" | Distance from reference point: {dist}km"
                
            lines.append(line)
            
        return "\n".join(lines)
