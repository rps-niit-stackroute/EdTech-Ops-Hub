import { useState } from "react";
import { api } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { toast } from "sonner";
import { Label } from "@/components/ui/label";
import { Slider } from "@/components/ui/slider";

export const DEFAULT_THRESHOLD = 50;

// The cut-off starts at the program's own value. Moving the slider changes this run only,
// unless it's kept for the program.
export function useThreshold(pick) {
  const [moved, setMoved] = useState(null); // {programId, value}
  const own = pick.program?.attendance_threshold ?? DEFAULT_THRESHOLD;
  const threshold = moved && moved.programId === pick.programId ? moved.value : own;
  return { own, threshold, setThreshold: (value) => setMoved({ programId: pick.programId, value }), reset: () => setMoved(null) };
}

export default function ThresholdControl({ pick, control, id, children }) {
  const { own, threshold, setThreshold } = control;
  const [saving, setSaving] = useState(false);

  const keep = async () => {
    setSaving(true);
    try {
      await api.put(`/programs/${pick.programId}/threshold`, { attendance_threshold: threshold });
      toast.success(`${pick.program.name} now uses ${threshold}%.`);
      pick.load();
    } catch (e) {
      toast.error(errorText(e, "Couldn't save the cut-off."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div>
      <div className="flex items-center justify-between">
        <Label className="label-caps">Attendance Threshold</Label>
        <span className="font-mono-data text-sm font-semibold text-blue-600" data-testid={`${id}-threshold-value`}>{threshold}%</span>
      </div>
      <Slider
        className="mt-4"
        min={0}
        max={100}
        step={5}
        value={[threshold]}
        onValueChange={(v) => setThreshold(v[0])}
        data-testid={`${id}-threshold-slider`}
      />
      <p className="mt-2 text-xs text-slate-400">{children}</p>
      {pick.program && threshold !== own && (
        <button
          type="button"
          className="mt-1 text-xs font-medium text-blue-600 hover:underline disabled:opacity-50"
          onClick={keep}
          disabled={saving}
          data-testid={`${id}-threshold-keep`}
        >
          Use {threshold}% for this program from now on (it uses {own}%)
        </button>
      )}
    </div>
  );
}
