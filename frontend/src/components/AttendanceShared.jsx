import { Label } from "@/components/ui/label";
import { Upload, FileSpreadsheet } from "lucide-react";

// Pieces shared by every attendance flow (Teams single / batch / feedback-only and Nuveda).

export function FileDrop({ id, label, accept, file, onChange, testid }) {
  return (
    <div>
      <Label className="label-caps">{label}</Label>
      <label
        htmlFor={id}
        className={`mt-2 flex cursor-pointer items-center gap-3 rounded-md border border-dashed px-4 py-4 transition-colors ${
          file ? "border-blue-400 bg-blue-50/50" : "border-slate-300 hover:border-slate-400 bg-slate-50"
        }`}
      >
        <div className="flex h-9 w-9 items-center justify-center rounded-md bg-white border border-slate-200">
          {file ? <FileSpreadsheet className="h-4 w-4 text-blue-600" /> : <Upload className="h-4 w-4 text-slate-400" />}
        </div>
        <div className="min-w-0">
          <div className="truncate text-sm font-medium text-slate-700">
            {file ? file.name : "Click to choose file"}
          </div>
          <div className="text-xs text-slate-400">{accept}</div>
        </div>
        <input
          id={id}
          type="file"
          accept={accept}
          className="hidden"
          data-testid={testid}
          onChange={(e) => onChange(e.target.files[0] || null)}
        />
      </label>
    </div>
  );
}

export async function extractErrorMessage(err, fallback) {
  if (!err.response?.data) return fallback;
  try {
    const text = await err.response.data.text();
    return JSON.parse(text).detail || fallback;
  } catch (parseErr) {
    console.debug("Could not parse error response body", parseErr);
    return fallback;
  }
}

export function downloadBlob(blobUrl, filename) {
  if (!blobUrl || !filename) return;
  const a = document.createElement("a");
  a.href = blobUrl;
  a.download = filename;
  a.click();
}

export function Stat({ label, value, className = "" }) {
  return (
    <div className="rounded-md bg-slate-50 p-3">
      <div className={`font-mono-data text-xl font-bold text-slate-900 ${className}`}>{value}</div>
      <div className="label-caps mt-0.5 !text-[0.6rem]">{label}</div>
    </div>
  );
}

export function FeedbackSummary({ feedback }) {
  if (!feedback.sheet_found) {
    return (
      <p className="mt-2 text-xs text-amber-700">
        This tracker has no Feedback sheet — nothing was added.
      </p>
    );
  }
  if (feedback.columns_missing) {
    return (
      <p className="mt-2 text-xs text-amber-700">
        The Feedback sheet is missing a Date or Participant Name column — nothing was added.
      </p>
    );
  }
  return (
    <>
      <div className="mt-2 grid grid-cols-3 gap-2 text-center">
        <Stat label="Added" value={feedback.added} className="text-green-600" />
        <Stat label="Already had" value={feedback.skipped_existing_dates} />
        <Stat label="Unmatched" value={feedback.unmatched_rows} className="text-amber-600" />
      </div>
      {feedback.unmatched_dates?.length > 0 && (
        <p className="mt-2 text-xs text-amber-700">
          No schedule found for: {feedback.unmatched_dates.join(", ")}
        </p>
      )}
    </>
  );
}
