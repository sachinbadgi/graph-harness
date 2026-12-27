import { BaseApiClient } from './SearchApiClient';

export class ConfigApiClient extends BaseApiClient {
  async updateConfig(cfg: Record<string, unknown>): Promise<unknown> {
    try {
      return await this.request('/api/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(cfg),
      });
    } catch (err) {
      return this.handleError(err);
    }
  }
}
