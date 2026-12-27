import React from 'react';
import { DiligenceChecklistPanel } from '../components/DiligenceChecklistPanel';

export const DiligenceDrawerPage: React.FC = () => (
  <main data-testid="diligence-drawer-page">
    <h1>Parcel Due Diligence Drawer</h1>
    <DiligenceChecklistPanel parcelId="AGRI-1020" />
  </main>
);
