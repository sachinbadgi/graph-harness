import React from 'react';
import { RiskAlertBanner } from '../components/RiskAlertBanner';

export const BadhaAlertsPage: React.FC = () => (
  <main data-testid="badha-alerts-page">
    <h1>Bādha Statutory &amp; Risk Alerts</h1>
    <RiskAlertBanner
      severity="HARD_REJECT"
      code="BADHA_CLASS_II_UNSANCTIONED"
      message="Collector permission required before transfer."
    />
  </main>
);
