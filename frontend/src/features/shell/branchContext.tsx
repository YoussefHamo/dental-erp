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
export function BranchProvider({ branches, children }: { branches: Branch[]; children: ReactNode }) {
  const [selectedId, setSelectedId] = useState<number | null>(() => {
    const raw = window.sessionStorage.getItem(KEY);
    return raw ? Number(raw) : null;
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
