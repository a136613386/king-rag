import { API_BASE_URL, AUTH_TOKEN_KEY, request } from "./client";
import type { ApiResponse, IndexJobDetail, IndexJobListItem, UploadDocumentResult } from "../types";

export interface UploadDocumentPayload {
  kbId: number;
  file: File;
  documentName?: string;
  contentType?: string;
}

export function listIndexJobs(kbId?: number) {
  const query = kbId ? `?kb_id=${kbId}` : "";
  return request<IndexJobListItem[]>(`/api/v1/index-jobs${query}`);
}

export function getIndexJob(jobId: string) {
  return request<IndexJobDetail>(`/api/v1/index-jobs/${jobId}`);
}

export function uploadDocument(
  payload: UploadDocumentPayload,
  onProgress?: (percent: number) => void,
): Promise<ApiResponse<UploadDocumentResult>> {
  return new Promise((resolve, reject) => {
    const formData = new FormData();
    formData.append("kb_id", String(payload.kbId));
    if (payload.documentName?.trim()) {
      formData.append("document_name", payload.documentName.trim());
    }
    if (payload.contentType?.trim()) {
      formData.append("content_type", payload.contentType.trim());
    }
    formData.append("file", payload.file);

    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE_URL}/api/v1/documents/upload`);
    const token = localStorage.getItem(AUTH_TOKEN_KEY);
    if (token) {
      xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    }

    xhr.upload.onprogress = (event) => {
      if (!event.lengthComputable || !onProgress) {
        return;
      }
      onProgress(Math.round((event.loaded / event.total) * 100));
    };

    xhr.onload = () => {
      try {
        const payloadData = JSON.parse(xhr.responseText) as ApiResponse<UploadDocumentResult>;
        if (xhr.status >= 200 && xhr.status < 300 && payloadData.code === "0") {
          resolve(payloadData);
          return;
        }
        reject(new Error(payloadData.message || `Upload failed: ${xhr.status}`));
      } catch (error) {
        reject(error instanceof Error ? error : new Error("Upload failed"));
      }
    };

    xhr.onerror = () => reject(new Error("Upload failed"));
    xhr.send(formData);
  });
}
