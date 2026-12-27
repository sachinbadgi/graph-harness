import React from 'react';
import { ParcelConfiguratorForm } from '../components/ParcelConfiguratorForm';

export const ConfiguratorPage: React.FC = () => (
  <main data-testid="configurator-page">
    <h1>Buyer Criteria &amp; Engine Configurator</h1>
    <ParcelConfiguratorForm />
  </main>
);
