import { handleUpload, type HandleUploadBody } from "@vercel/blob/client";
import { NextResponse } from "next/server";

import { ACCEPTED_MIME_TYPES, MAX_FILE_BYTES } from "@/lib/limits";

// Blob's own expiry (whole days, evaluated daily), a backstop for the backend's
// DATA_TTL_HOURS cleanup. Set BLOB_TTL_DAYS=0 to disable.
const BLOB_TTL_DAYS = Number(process.env.BLOB_TTL_DAYS ?? "1");

// Vercel Blob client-upload token exchange. The browser uploads the file
// straight to Blob, so the bytes never pass through a Vercel function and the
// 4.5 MB request-body limit does not apply.
export async function POST(request: Request): Promise<NextResponse> {
  let body: HandleUploadBody;
  try {
    body = (await request.json()) as HandleUploadBody;
  } catch {
    return NextResponse.json(
      { error: { code: "validation_error", message: "Invalid upload request." } },
      { status: 400 },
    );
  }

  try {
    const jsonResponse = await handleUpload({
      body,
      request,
      onBeforeGenerateToken: async (pathname) => {
        if (!pathname.startsWith("uploads/") || pathname.includes("..")) {
          throw new Error("Invalid upload path.");
        }
        return {
          allowedContentTypes: ACCEPTED_MIME_TYPES,
          maximumSizeInBytes: MAX_FILE_BYTES,
          addRandomSuffix: true,
          ...(BLOB_TTL_DAYS > 0 ? { ttlDays: BLOB_TTL_DAYS } : {}),
        };
      },
      // Not used: Blob cannot call localhost, so the browser registers the
      // upload with the backend itself (POST /api/documents) once it finishes.
    });
    return NextResponse.json(jsonResponse);
  } catch (error) {
    const message = error instanceof Error ? error.message : "Upload could not be authorised.";
    return NextResponse.json(
      { error: { code: "invalid_upload", message } },
      { status: 400 },
    );
  }
}
