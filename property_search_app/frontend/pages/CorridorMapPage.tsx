import React from 'react';
import { CorridorMapView } from '../components/CorridorMapView';
import { SearchFilterBar } from '../components/SearchFilterBar';

export const CorridorMapPage: React.FC = () => (
  <main data-testid="corridor-map-page">
    <h1>Pune–Sangli Farmland Corridor</h1>
    <SearchFilterBar />
    <CorridorMapView />
  </main>
);
