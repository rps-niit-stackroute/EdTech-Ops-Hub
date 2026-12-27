import { Card } from "@/components/ui/card";

export default function Panel({ title, note, right, testid, className = "", children }) {
  return (
    <Card className={`flex flex-col rounded-md ${className}`} data-testid={testid}>
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 px-5 pb-3 pt-4">
        <div>
          <h2 className="font-display text-base font-bold text-foreground">{title}</h2>
          {note && <p className="mt-0.5 text-xs text-muted-foreground">{note}</p>}
        </div>
        {right}
      </div>
      {children}
    </Card>
  );
}
