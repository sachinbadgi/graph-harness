import React from 'react';

export interface CorridorMapViewProps {
  corridorName?: string;
  selectedTaluka?: string;
}

export const CorridorMapView: React.FC<CorridorMapViewProps> = ({
  corridorName = 'Pune–Sangli NH-48 Corridor',
  selectedTaluka = 'Miraj',
}) => (
  <section data-testid="corridor-map-view" aria-label={corridorName}>
    <h2>{corridorName}</h2>
    <p>Active Taluka: {selectedTaluka}</p>
  </section>
);
