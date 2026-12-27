import { Button } from "@/components/ui/button";
import { ChevronLeft, ChevronRight } from "lucide-react";

export default function MonthStepper({ label, onMove, atStart = false }) {
  return (
    <div className="flex items-center gap-1">
      <Button variant="outline" size="sm" className="h-9 w-9 p-0" onClick={() => onMove(-1)} disabled={atStart} aria-label="Previous month" data-testid="month-prev"><ChevronLeft className="h-4 w-4" /></Button>
      <span className="w-36 text-center text-sm font-semibold text-foreground" data-testid="month-label" aria-live="polite">{label}</span>
      <Button variant="outline" size="sm" className="h-9 w-9 p-0" onClick={() => onMove(1)} aria-label="Next month" data-testid="month-next"><ChevronRight className="h-4 w-4" /></Button>
    </div>
  );
}
