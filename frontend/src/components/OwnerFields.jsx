import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Loader2, UserCheck } from "lucide-react";

const NOBODY = "none"; // Radix Select has no empty value

// Accounts a program can belong to. Only administrators can list them.
export function useAccounts(enabled) {
  const [accounts, setAccounts] = useState([]);
  useEffect(() => {
    if (!enabled) return;
    api.get("/users")
      .then((r) => setAccounts((r.data || []).filter((u) => ["admin", "team_member"].includes(u.role))))
      .catch((err) => { console.error("Failed to load accounts", err); toast.error("Couldn't load the list of people."); });
  }, [enabled]);
  return accounts;
}

export function OwnerFields({ accounts, ownerId, backupId, onChange }) {
  const people = accounts.map((u) => ({ id: u.id, name: u.name || u.username }));
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      <div>
        <Label className="label-caps">Owner *</Label>
        <Select value={ownerId || ""} onValueChange={(v) => onChange({ owner_id: v, ...(v === backupId ? { backup_id: null } : {}) })}>
          <SelectTrigger className="mt-1" data-testid="owner-select"><SelectValue placeholder="Choose a person" /></SelectTrigger>
          <SelectContent>
            {people.map((u) => <SelectItem key={u.id} value={u.id}>{u.name}</SelectItem>)}
          </SelectContent>
        </Select>
      </div>
      <div>
        <Label className="label-caps">Covering (optional)</Label>
        <Select value={backupId || NOBODY} onValueChange={(v) => onChange({ backup_id: v === NOBODY ? null : v })}>
          <SelectTrigger className="mt-1" data-testid="backup-select"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value={NOBODY}>Nobody</SelectItem>
            {people.filter((u) => u.id !== ownerId).map((u) => <SelectItem key={u.id} value={u.id}>{u.name}</SelectItem>)}
          </SelectContent>
        </Select>
      </div>
    </div>
  );
}

// Changing who an existing program belongs to (administrators).
export function OwnerEditor({ program, onSaved }) {
  const accounts = useAccounts(true);
  const [value, setValue] = useState({ owner_id: program.owner_id, backup_id: program.backup_id });
  const [saving, setSaving] = useState(false);
  const changed = value.owner_id !== program.owner_id || (value.backup_id || null) !== (program.backup_id || null);

  const save = async () => {
    setSaving(true);
    try {
      const r = await api.put(`/programs/${program.id}/owner`, value);
      toast.success(r.data.owner_id !== program.owner_id
        ? `${program.name} is now in ${r.data.owner_name}'s workspace.`
        : r.data.backup_id ? `${r.data.backup_name} now covers ${program.name}.` : `Nobody covers ${program.name} now.`);
      onSaved();
    } catch (e) {
      toast.error(errorText(e, "Couldn't change the owner."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div data-testid="owner-editor">
      <OwnerFields accounts={accounts} ownerId={value.owner_id} backupId={value.backup_id}
        onChange={(patch) => setValue((v) => ({ ...v, ...patch }))} />
      <p className="mt-2 text-xs text-slate-500">
        The program and its reminders show in both people&apos;s workspaces.
        {program.team_member && program.team_member !== program.owner_name && (
          <> It is currently listed under <b>{program.team_member}</b>; changing the owner updates that name.</>
        )}
      </p>
      <Button className="mt-3" size="sm" onClick={save} disabled={!changed || !value.owner_id || saving} data-testid="owner-save-btn">
        {saving ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <UserCheck className="mr-2 h-4 w-4" />} Save owner
      </Button>
    </div>
  );
}
