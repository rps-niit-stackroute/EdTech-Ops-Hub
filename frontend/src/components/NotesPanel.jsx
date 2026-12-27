import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { fmtDate } from "@/lib/dates";
import { errorText } from "@/lib/errors";
import { programLabel, WRAP_NAME } from "@/lib/programs";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Loader2, Lock, Pencil, Plus, Trash2 } from "lucide-react";

const NO_PROGRAM = "none";
const EMPTY = { text: "", program_id: null, due_date: "" };

function NoteForm({ initial = EMPTY, programs, onSave, onCancel, id }) {
  const [form, setForm] = useState(initial);
  const [saving, setSaving] = useState(false);
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const save = async () => {
    setSaving(true);
    const ok = await onSave({ ...form, due_date: form.due_date || null });
    setSaving(false);
    if (ok) setForm(EMPTY);
  };
  // A note can belong to a program that has since moved to someone else.
  const known = !form.program_id || programs.some((p) => p.id === form.program_id);
  return (
    <div className="space-y-2">
      <Textarea rows={2} placeholder="Write a note" aria-label="Note" value={form.text} maxLength={2000}
        onChange={(e) => set({ text: e.target.value })} data-testid={`${id}-text`} />
      <div className="flex flex-wrap gap-2">
        <Select value={known && form.program_id ? form.program_id : NO_PROGRAM} onValueChange={(v) => set({ program_id: v === NO_PROGRAM ? null : v })}>
          <SelectTrigger className={`${WRAP_NAME} min-h-8 min-w-[8rem] flex-1 text-xs`} aria-label="Program" data-testid={`${id}-program`}><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value={NO_PROGRAM}>No program</SelectItem>
            {programs.map((p) => <SelectItem key={p.id} value={p.id}>{programLabel(p)}</SelectItem>)}
          </SelectContent>
        </Select>
        <Input type="date" className="h-8 w-36 text-xs" aria-label="Due date (optional)" value={form.due_date || ""}
          onChange={(e) => set({ due_date: e.target.value })} data-testid={`${id}-due`} />
      </div>
      <div className="flex gap-2">
        <Button size="sm" onClick={save} disabled={saving || !form.text.trim()} data-testid={`${id}-save`}>
          {saving ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Plus className="mr-1.5 h-3.5 w-3.5" />}
          {onCancel ? "Save" : "Add note"}
        </Button>
        {onCancel && <Button size="sm" variant="ghost" onClick={onCancel}>Cancel</Button>}
      </div>
    </div>
  );
}

export default function NotesPanel({ programs, today }) {
  const [notes, setNotes] = useState(null);
  const [failed, setFailed] = useState(false);
  const [editing, setEditing] = useState(null);

  const load = useCallback(() => api.get("/notes")
    .then((r) => { setNotes(r.data.notes); setFailed(false); })
    .catch((err) => { console.error("Failed to load notes", err); setFailed(true); }), []);
  useEffect(() => { load(); }, [load]);

  const run = async (call, message) => {
    try {
      await call();
      await load();
      return true;
    } catch (e) {
      toast.error(errorText(e, message));
      return false;
    }
  };
  const add = (form) => run(() => api.post("/notes", form), "Couldn't save the note.");
  const saveEdit = async (id, form) => {
    const ok = await run(() => api.put(`/notes/${id}`, form), "Couldn't save the note.");
    if (ok) setEditing(null);
    return ok;
  };

  return (
    <Card className="rounded-md border-slate-200 p-5" data-testid="notes-panel">
      <h2 className="font-display text-lg font-bold text-slate-900">Notes</h2>
      <p className="mt-0.5 flex items-center gap-1 text-xs text-slate-500"><Lock className="h-3 w-3 shrink-0" /> Only you can see these</p>
      <div className="mt-3"><NoteForm programs={programs} onSave={add} id="note" /></div>

      {failed && (
        <p className="mt-4 text-xs text-red-600" data-testid="notes-error">
          Couldn&apos;t load your notes. <button type="button" className="font-medium underline" onClick={load}>Try again</button>
        </p>
      )}
      <ul className="mt-4 divide-y divide-slate-100">
        {(notes || []).map((n) => (
          <li key={n.id} className="py-2.5" data-testid="note-row">
            {editing === n.id ? (
              <NoteForm initial={n} programs={programs} onSave={(f) => saveEdit(n.id, { text: f.text, program_id: f.program_id, due_date: f.due_date })}
                onCancel={() => setEditing(null)} id="note-edit" />
            ) : (
              <div className="flex items-start gap-2.5">
                <Checkbox className="mt-0.5" checked={n.done} aria-label="Done" data-testid="note-done"
                  onCheckedChange={(v) => run(() => api.put(`/notes/${n.id}`, { done: !!v }), "Couldn't update the note.")} />
                <div className="min-w-0 flex-1">
                  <p className={`whitespace-pre-wrap break-words text-sm ${n.done ? "text-slate-400 line-through" : "text-slate-800"}`}>{n.text}</p>
                  <p className="mt-0.5 text-[11px] text-slate-500">
                    {programs.filter((p) => p.id === n.program_id).map(programLabel)}
                    {n.due_date && (
                      <span className={!n.done && n.due_date < today ? "font-medium text-red-600" : ""}>
                        {programs.some((p) => p.id === n.program_id) ? " · " : ""}due {fmtDate(n.due_date)}
                      </span>
                    )}
                  </p>
                </div>
                <Button size="sm" variant="ghost" className="h-7 w-7 p-0 text-slate-400" aria-label="Edit note" onClick={() => setEditing(n.id)} data-testid="note-edit-btn"><Pencil className="h-3.5 w-3.5" /></Button>
                <Button size="sm" variant="ghost" className="h-7 w-7 p-0 text-slate-400 hover:text-red-600" aria-label="Delete note"
                  onClick={() => run(() => api.delete(`/notes/${n.id}`), "Couldn't delete the note.")} data-testid="note-delete"><Trash2 className="h-3.5 w-3.5" /></Button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}
