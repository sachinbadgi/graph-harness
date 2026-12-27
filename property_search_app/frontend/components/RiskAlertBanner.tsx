import React from 'react';

export interface RiskAlertBannerProps {
  severity: 'HARD_REJECT' | 'WARNING';
  code: string;
  message: string;
}

export const RiskAlertBanner: React.FC<RiskAlertBannerProps> = ({
  severity,
  code,
  message,
}) => (
  <div role="alert" data-testid="risk-alert-banner" data-severity={severity}>
    <strong>{code}</strong>: {message}
  </div>
);
