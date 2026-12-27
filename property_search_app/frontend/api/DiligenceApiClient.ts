import { BaseApiClient } from './SearchApiClient';

export class DiligenceApiClient extends BaseApiClient {
  async getDiligence(parcelId: string): Promise<unknown> {
    try {
      return await this.request(`/api/diligence/${encodeURIComponent(parcelId)}`);
    } catch (err) {
      return this.handleError(err);
    }
  }
}
