import { createContext, useContext, useMemo, useState, type ReactNode } from "react";

import type { Branch } from "../auth/types";

interface BranchState {
  branches: Branch[];
  current: Branch | null;
  select: (id: number) => void;
}

const Ctx = createContext<BranchState | null>(null);
const KEY = "dental.branch";

/** UI-only state: which of the user's permitted branches is shown. Authorisation stays on the
 *  server; this list comes from /auth/me/ and a stored id outside it is ignored. */
export function BranchProvider({
  branches: permitted,
  defaultBranchId,
  children,
}: {
  branches: Branch[];
  /** Where to land when nothing is stored: the branch of the person's last shift. */
  defaultBranchId?: number | null;
  children: ReactNode;
}) {
  // Inactive branches stay readable on the server (history) but are not a place to work in.
  const branches = useMemo(() => permitted.filter((b) => b.is_active), [permitted]);
  const [selectedId, setSelectedId] = useState<number | null>(() => {
    const raw = window.sessionStorage.getItem(KEY);
    if (raw) return Number(raw);
    // No choice stored: the branch they were last on, not whichever one sorts first.
    return defaultBranchId ?? null;
  });
  const value = useMemo<BranchState>(() => {
    const current = branches.find((b) => b.id === selectedId) ?? branches[0] ?? null;
    return {
      branches,
      current,
      select: (id) => {
        if (!branches.some((b) => b.id === id)) return;
        window.sessionStorage.setItem(KEY, String(id));
        setSelectedId(id);
      },
    };
  }, [branches, selectedId]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useBranch(): BranchState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useBranch outside BranchProvider");
  return v;
}
