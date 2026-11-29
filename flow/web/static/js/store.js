// Application state: the catalog, the loaded block and its results, the selection of PDKs and
// cases (their product is the series every panel shows), and a small event bus.

// the curves' colours in order, as a light page takes them (frida_core.palette.curves: blue, red,
// green, orange, purple, brown, yellow, grey; a ninth curve the first again); paper.js's tone()
// gives each one's shade on the dark page
export const COLORS = [
    "#3584E4", "#E01B24", "#2EC27E", "#FF7800",
    "#9141AC", "#986A44", "#E5A50A", "#5E5C64",
];
export const DASHES = ["solid", "dash", "dot", "dashdot", "longdash", "longdashdot"];
export const SYMBOLS = ["circle", "square", "diamond", "triangle-up", "triangle-down", "x"];

const listeners = new Map();

export function on(event, callback) {
    if (!listeners.has(event)) listeners.set(event, new Set());
    listeners.get(event).add(callback);
    return () => listeners.get(event).delete(callback);
}

// the page's bar (app.js): the shown state's controls, in the toolbar of the panel that hosts them
let bar = { mode: null, nodes: [] };

export function setBar(mode, nodes) {
    bar = { mode, nodes };
    emit("bar", bar);
}

// ``slot`` holds the bar while the shown state is one of ``modes``; returns the unsubscriber
export function hostBar(slot, modes) {
    const render = ({ mode, nodes }) => modes.includes(mode) && slot.replaceChildren(...nodes);
    render(bar);
    return on("bar", render);
}

export function emit(event, payload) {
    for (const callback of listeners.get(event) || []) {
        try {
            callback(payload);
        } catch (error) {
            console.error(error);
            status(`${event}: ${error.message}`, true);
        }
    }
}

export const state = {
    catalog: null,
    block: null,
    results: null,
    pdks: new Set(),
    cases: new Set(),
    hidden: new Set(), // series keys hidden from every panel
    focus: null, // the series key layouts and schematics follow
    excludedPoints: new Set(), // `${dataset}|${series}|${field}|${index}`
    layerVisible: {},
    cursor: "",
};

export function status(message, error = false) {
    emit("status", { message, error });
}

export function store(key, value) {
    try {
        localStorage.setItem(`frida.${key}`, JSON.stringify(value));
    } catch (error) {
        /* private windows have no storage */
    }
}

export function recall(key, fallback) {
    try {
        const value = localStorage.getItem(`frida.${key}`);
        return value === null ? fallback : JSON.parse(value);
    } catch (error) {
        return fallback;
    }
}

const cache = new Map();

// the server's answer to /api/<kind>?<params>; a snapshot (window.FRIDA_SNAPSHOT: the page published
// without its server, flow/web/artifactifier.py) holds each as a file named by its query, typed by its
// extension
const API_TYPES = { wave: "json", log: "txt", figure: "svg", report: "html" };
export function apiUrl(kind, params) {
    const query = new URLSearchParams(params).toString();
    return window.FRIDA_SNAPSHOT ? `api/${kind}/${query.replace(/[^A-Za-z0-9._-]/g, "_")}.${API_TYPES[kind]}` : `api/${kind}?${query}`;
}

export function fetchData(path, kind = "json") {
    const key = `${kind}:${path}`;
    if (!cache.has(key)) {
        cache.set(
            key,
            fetch(`data/${path}`).then((response) => {
                if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
                return kind === "json" ? response.json() : response.text();
            }),
        );
        cache.get(key).catch(() => cache.delete(key));
    }
    return cache.get(key);
}

export async function loadCatalog() {
    state.catalog = await fetchData("catalog.json");
    emit("catalog", state.catalog);
    return state.catalog;
}

export async function loadBlock(name) {
    status(`Loading ${name}…`);
    const [block, results] = await Promise.all([fetchData(`${name}/block.json`), fetchData(`${name}/results.json`)]);
    state.block = block;
    state.results = results;
    // first visit: the first instance, in every PDK
    const saved = recall(`selection.v2.${name}`, null);
    const pdks = blockPdks();
    const cases = Object.keys(block.cases);
    state.pdks = new Set((saved?.pdks || pdks).filter((pdk) => pdks.includes(pdk)));
    state.cases = new Set((saved?.cases || cases.slice(0, 1)).filter((name) => cases.includes(name)));
    if (!state.pdks.size && pdks.length) state.pdks.add(pdks[0]);
    if (!state.cases.size && cases.length) state.cases.add(cases[0]);
    state.hidden = new Set(saved?.hidden || []);
    state.excludedPoints = new Set(saved?.points || []);
    state.focus = saved?.focus || null;
    store("block", name);
    emit("block", block);
    selectionChanged();
    status(`${block.title}: ${cases.length} cases, ${block.datasets.length} result sets, ${block.layouts.length} layouts`);
}

export function blockPdks() {
    const block = state.block;
    if (!block) return [];
    const known = new Set([...block.pdks, ...block.layouts.map((item) => item.pdk)]);
    // catalog order; a study's results across PDKs ("all") last
    return [...state.catalog.pdks.filter((pdk) => known.has(pdk)), ...[...known].filter((pdk) => !state.catalog.pdks.includes(pdk))];
}

export function caseNames() {
    return state.block ? Object.keys(state.block.cases) : [];
}

// every selected PDK and case, PDKs in catalog order, cases in the block's order; colour by case
// when several cases are shown, else by PDK; PDKs then differ by dash and marker
export function series({ includeHidden = false } = {}) {
    if (!state.block) return [];
    const pdks = blockPdks().filter((pdk) => state.pdks.has(pdk));
    const cases = caseNames().filter((name) => state.cases.has(name));
    const byCase = cases.length > 1;
    const out = [];
    for (const name of cases) {
        for (const pdk of pdks) {
            const key = `${pdk}|${name}`;
            const caseIndex = caseNames().indexOf(name);
            const pdkIndex = Math.max(0, blockPdks().indexOf(pdk));
            const color = COLORS[(byCase ? caseIndex : pdkIndex) % COLORS.length];
            const item = {
                key,
                pdk,
                case: name,
                color,
                dash: byCase && pdks.length > 1 ? DASHES[pdkIndex % DASHES.length] : "solid",
                symbol: byCase && pdks.length > 1 ? SYMBOLS[pdkIndex % SYMBOLS.length] : "circle",
                label: pdks.length > 1 && cases.length > 1 ? `${name} · ${pdk}` : cases.length > 1 ? name : pdk,
                hidden: state.hidden.has(key),
            };
            if (includeHidden || !item.hidden) out.push(item);
        }
    }
    return out;
}

export function focusSeries() {
    const all = series();
    return all.find((item) => item.key === state.focus) || all[0] || null;
}

export function selectionChanged() {
    if (state.block) {
        store(`selection.v2.${state.block.name}`, {
            pdks: [...state.pdks],
            cases: [...state.cases],
            hidden: [...state.hidden],
            points: [...state.excludedPoints],
            focus: state.focus,
        });
    }
    emit("selection");
}

export function setFocus(key) {
    state.focus = key;
    selectionChanged();
    emit("focus", key);
}

export function toggle(set, value) {
    if (set.has(value)) set.delete(value);
    else set.add(value);
}
