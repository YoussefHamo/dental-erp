/** Plain sentences for what a save is about to change.
 *
 * The rule from the brief: someone who does not know what an override is must still be able to
 * read this and say yes or no. So no codenames, no "grant", no "deny" — the person, the branch
 * and the consequence in words. */

import type { BranchRow, CatalogueModule, Override, OverrideEffect, RoleOption, StaffRow } from "./types";

export interface StaffChangeInput {
  staff: StaffRow;
  roles: RoleOption[];
  branches: BranchRow[];
  modules: CatalogueModule[];
  roleId: number;
  branchIds: number[];
  overrides: Record<string, OverrideEffect | "">;
  grade: string;
  grades: { code: string; name_ar: string }[];
}

const gradeName = (grades: { code: string; name_ar: string }[], code: string) =>
  grades.find((g) => g.code === code)?.name_ar ?? (code || "بدون درجة");

const permissionName = (modules: CatalogueModule[], codename: string) => {
  for (const module of modules) {
    const found = module.permissions.find((p) => p.codename === codename);
    if (found) return found.name_ar;
  }
  return codename;
};

export function describeStaffChange(input: StaffChangeInput): string[] {
  const { staff, roles, branches, modules, roleId, branchIds, overrides, grade, grades } = input;
  const lines: string[] = [];

  const role = roles.find((r) => r.id === roleId);
  if (role && roleId !== staff.role.id) {
    lines.push(`الدور بيتغير من "${staff.role.name_ar}" إلى "${role.name_ar}".`);
  }

  const branchName = (id: number) => branches.find((b) => b.id === id)?.name_ar ?? String(id);
  const had = new Set(staff.branches.map((b) => b.id));
  const now = new Set(branchIds);
  const added = [...now].filter((id) => !had.has(id)).map(branchName);
  const removed = [...had].filter((id) => !now.has(id)).map(branchName);
  if (added.length > 0) lines.push(`بيتضاف على فرع: ${added.join("، ")}.`);
  if (removed.length > 0) lines.push(`بيتشال من فرع: ${removed.join("، ")}.`);

  const wasGrade = staff.grade ?? "";
  if (grade !== wasGrade) {
    lines.push(`الدرجة بتتغير من "${gradeName(grades, wasGrade)}" إلى "${gradeName(grades, grade)}".`);
  }

  const was = new Map(staff.overrides.map((o) => [o.codename, o.effect]));
  for (const [codename, effect] of Object.entries(overrides)) {
    if (effect !== "grant" && effect !== "deny") continue;
    if (was.get(codename) === effect) continue;
    const name = permissionName(modules, codename);
    if (effect === "grant") {
      lines.push(`يقدر يعمل "${name}" حتى لو دوره مبيسمحش بكده.`);
    } else {
      lines.push(`مش هيقدر يعمل "${name}" حتى لو دوره بيسمح بكده.`);
    }
  }
  for (const [codename, effect] of was) {
    if (overrides[codename] === "" || overrides[codename] === undefined) {
      const name = permissionName(modules, codename);
      lines.push(
        effect === "grant"
          ? `مش هيبقى له استثناء على "${name}": هيرجع لحكم دوره.`
          : `هيترفع المنع عن "${name}": هيرجع لحكم دوره.`,
      );
    }
  }

  return lines;
}

export function nextOverrides(overrides: Record<string, OverrideEffect | "">): Override[] {
  return Object.entries(overrides)
    .filter((entry): entry is [string, OverrideEffect] => entry[1] === "grant" || entry[1] === "deny")
    .map(([codename, effect]) => ({ codename, effect }));
}
