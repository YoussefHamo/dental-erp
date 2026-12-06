import { createContext, useContext, useMemo, useState, type ReactNode } from "react";

import type { Branch } from "../auth/types";

interface BranchState {
  branches: Branch[];
  current: Branch | null;
  select: (id: number) => void;
  /** True while the shell is showing the whole centre rather than one branch. Only a role that
   *  sees every branch can choose it; every other account always reads one branch. */
  allSelected: boolean;
  /** The role may stand in the centre at all, so the menu can offer it. */
  allAvailable: boolean;
  selectAll: () => void;
}

const Ctx = createContext<BranchState | null>(null);
const KEY = "dental.branch";
const ALL = "all";

/** UI-only state: which of the user's permitted branches is shown. Authorisation stays on the
 *  server; this list comes from /auth/me/ and a stored id outside it is ignored. */
export function BranchProvider({
  branches: permitted,
  defaultBranchId,
  allBranches = false,
  children,
}: {
  branches: Branch[];
  /** Where to land when nothing is stored: the branch of the person's last shift. */
  defaultBranchId?: number | null;
  /** The role sees every branch, so "كل الفروع" is a place it can stand. */
  allBranches?: boolean;
  children: ReactNode;
}) {
  // Inactive branches stay readable on the server (history) but are not a place to work in.
  const branches = useMemo(() => permitted.filter((b) => b.is_active), [permitted]);
  const [selectedId, setSelectedId] = useState<number | null>(() => {
    const raw = window.sessionStorage.getItem(KEY);
    if (raw === ALL) return null;
    if (raw) return Number(raw);
    // No choice stored: the branch they were last on, not whichever one sorts first.
    return defaultBranchId ?? null;
  });
  // The centre view is the default for a role that sees every branch: that is what these screens
  // showed before a branch could be chosen, and a report that silently dropped five branches
  // because of a stored id would be worse than the one that ignored the choice (Main, 6 Dec).
  const [allSelected, setAllSelected] = useState<boolean>(() => {
    const raw = window.sessionStorage.getItem(KEY);
    if (raw === ALL) return true;
    if (raw) return false;
    return allBranches;
  });
  const value = useMemo<BranchState>(() => {
    const current = branches.find((b) => b.id === selectedId) ?? branches[0] ?? null;
    return {
      branches,
      current,
      allSelected: allBranches && allSelected,
      allAvailable: allBranches,
      select: (id) => {
        if (!branches.some((b) => b.id === id)) return;
        window.sessionStorage.setItem(KEY, String(id));
        setSelectedId(id);
        setAllSelected(false);
      },
      selectAll: () => {
        if (!allBranches) return;
        window.sessionStorage.setItem(KEY, ALL);
        setAllSelected(true);
      },
    };
  }, [branches, selectedId, allBranches, allSelected]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useBranch(): BranchState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useBranch outside BranchProvider");
  return v;
}
