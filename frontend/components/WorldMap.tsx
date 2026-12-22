'use client';

import { useEffect, useRef, useState } from 'react';
import type { FeatureCollection } from 'geojson';

export default function WorldMap({ countries, onSelect }: { countries: Record<string, number>; onSelect?: (code: string) => void }) {
  const holder = useRef<HTMLDivElement>(null);
  const [selected, setSelected] = useState<{ name: string; count: number } | null>(null);
  useEffect(() => {
    if (!holder.current) return;
    let alive = true;
    let cleanup = () => {};
    Promise.all([import('maplibre-gl'), fetch('/countries-110m.geojson').then((r) => r.json() as Promise<FeatureCollection>)]).then(([module, geo]) => {
      if (!alive || !holder.current) return;
      const maplibregl = module;
      maplibregl.setWorkerUrl('/maplibre-gl-worker.mjs');
      maplibregl.setWorkerCount(2);
      const collection: FeatureCollection = {
        ...geo,
        features: geo.features.map((feature) => ({ ...feature, properties: {
          ...feature.properties,
          node_count: countries[String(feature.properties?.['ISO3166-1-Alpha-2'] || '')] || 0,
        } })),
      };
      const map = new maplibregl.Map({
        container: holder.current,
        style: { version: 8, sources: {}, layers: [{ id: 'ocean', type: 'background', paint: { 'background-color': '#0a1a28' } }] },
        center: [0, 14], zoom: 0, minZoom: 0, maxZoom: 6,
        attributionControl: false,
      });
      map.on('error', () => setSelected({ name: 'Map rendering unavailable', count: 0 }));
      map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right');
      map.on('load', () => {
        map.fitBounds([[-170, -60], [190, 80]], { padding: 8, duration: 0 });
        map.addSource('countries', { type: 'geojson', data: collection });
        map.addLayer({ id: 'countries-fill', type: 'fill', source: 'countries', paint: {
          'fill-color': ['interpolate', ['linear'], ['get', 'node_count'], 0, '#20394a', 1, '#23546c', 50, '#1d7992', 300, '#25a9b0', 1500, '#f3a33a'],
          'fill-opacity': 0.88,
        } });
        map.addLayer({ id: 'countries-line', type: 'line', source: 'countries', paint: { 'line-color': '#0b2536', 'line-width': 0.7 } });
        map.on('click', 'countries-fill', (event) => {
          const properties = event.features?.[0]?.properties;
          if (properties) {
            setSelected({ name: String(properties.name), count: Number(properties.node_count) });
            onSelect?.(String(properties['ISO3166-1-Alpha-2']));
          }
        });
        map.on('mouseenter', 'countries-fill', () => { map.getCanvas().style.cursor = 'pointer'; });
        map.on('mouseleave', 'countries-fill', () => { map.getCanvas().style.cursor = ''; });
      });
      cleanup = () => map.remove();
    }).catch(() => { if (alive) setSelected({ name: 'Map unavailable', count: 0 }); });
    return () => { alive = false; cleanup(); };
  }, [countries, onSelect]);
  return <div className="world-wrap"><div ref={holder} className="world-map" aria-label="Country-level distribution of observed reachable nodes" />
    <div className="map-legend"><span>FEWER OBSERVED</span><i /><span>MORE OBSERVED</span></div>
    {selected && <div className="map-selection">{selected.name} <strong>{selected.count.toLocaleString()}</strong> observed endpoints</div>}
  </div>;
}
