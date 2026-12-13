// Starter symptom lists per condition. Every item is a 0-10 severity rating (0 = none, 10 = worst) that
// the person can rename, remove, or add to. These are logging prompts, not validated clinical instruments.

export const OVERALL = { id: 'overall', label: 'Overall symptoms' };

export const CONDITIONS = [
  { id: 'ra', label: 'Rheumatoid arthritis', symptoms: ['Joint pain', 'Morning stiffness', 'Swollen joints', 'Fatigue'] },
  { id: 'lupus', label: 'Lupus', symptoms: ['Joint pain', 'Fatigue', 'Skin rash', 'Brain fog'] },
  { id: 'ibd', label: "Crohn's disease or ulcerative colitis", symptoms: ['Abdominal pain', 'Bowel urgency', 'Bloating', 'Fatigue'] },
  { id: 'celiac', label: 'Celiac disease', symptoms: ['Abdominal pain', 'Bloating', 'Diarrhea', 'Fatigue', 'Brain fog'] },
  { id: 'ms', label: 'Multiple sclerosis', symptoms: ['Fatigue', 'Numbness or tingling', 'Walking or balance trouble', 'Low mood'] },
  { id: 'psoriasis', label: 'Psoriasis or psoriatic arthritis', symptoms: ['Skin itch', 'Skin flare', 'Joint pain', 'Fatigue'] },
  { id: 'hashimoto', label: "Hashimoto's thyroiditis", symptoms: ['Fatigue', 'Feeling cold', 'Brain fog', 'Low mood'] },
  { id: 'sjogren', label: "Sjögren's disease", symptoms: ['Dry eyes', 'Dry mouth', 'Fatigue', 'Joint pain'] },
  { id: 'other', label: 'Another autoimmune condition', symptoms: ['Pain', 'Fatigue'] },
  { id: 'at_risk', label: 'Not diagnosed, but at risk or worried', symptoms: ['Fatigue', 'Digestive symptoms', 'Joint pain'] },
];

export function conditionLabel(id) {
  return CONDITIONS.find((c) => c.id === id)?.label ?? id;
}

function symptomId(label) {
  return label
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_|_$/g, '');
}

/** Overall first, then each condition's items without duplicates (at most 6 items in total). */
export function starterSymptoms(conditionIds, max = 6) {
  const out = [OVERALL];
  for (const cid of conditionIds) {
    const c = CONDITIONS.find((x) => x.id === cid);
    for (const label of c?.symptoms ?? []) {
      const id = symptomId(label);
      if (!out.some((s) => s.id === id)) out.push({ id, label });
    }
  }
  return out.slice(0, max);
}

export function newSymptom(label, existing) {
  let id = symptomId(label) || 'symptom';
  let n = 2;
  const base = id;
  while (existing.some((s) => s.id === id)) id = `${base}_${n++}`;
  return { id, label: label.trim() };
}
