type Labelled = { id: string; macro_processes: string[] };

/** I macroprocessi che il backend ricaverebbe dai nomi scritti sui processi di prova. */
export function macrosOf(processes: Labelled[]) {
  const names = [...new Set(processes.flatMap(process => process.macro_processes))];
  return names.map(name => ({
    id: `macro-${name}`, client_id: "demo", parent_id: null, level: 0, name, owner: "", framework_code: null,
    process_ids: processes.filter(process => process.macro_processes.includes(name)).map(process => process.id),
  }));
}
