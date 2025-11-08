import apiClient from './apiClient';

export const fileService = {
  async uploadFile(userId, file) {
    const formData = new FormData();
    formData.append('file', file);

    try {
      const response = await apiClient.post(`/files/upload/${userId}`, formData, {
        headers: {
         
        },
      });
      return response;
    } catch (error) {
      console.error('File upload failed:', error.message);
      throw error;
    }
  },
};
