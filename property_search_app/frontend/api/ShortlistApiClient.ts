import { BaseApiClient } from './SearchApiClient';

export class ShortlistApiClient extends BaseApiClient {
  async getShortlist(params?: Record<string, string>): Promise<unknown> {
    try {
      const qs = params ? `?${new URLSearchParams(params).toString()}` : '';
      return await this.request(`/api/shortlist${qs}`);
    } catch (err) {
      return this.handleError(err);
    }
  }
}
