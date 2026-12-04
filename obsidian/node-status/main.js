const { Plugin, ItemView, requestUrl } = require('obsidian');
const VIEW = 'second-brain-node-status';
const PAGE_SIZE = 50;

class NodeStatusView extends ItemView {
  constructor(leaf, plugin) { super(leaf); this.plugin = plugin; this.page = 0; this.query = ''; this.selected = null; this.indexStatus = null; this.indexError = false; }
  getViewType() { return VIEW; }
  getDisplayText() { return 'Second Brain Node Status'; }
  getIcon() { return 'network'; }
  async onOpen() { this.render(); }
  render() {
    const root = this.contentEl;
    root.empty();
    root.addClass('sb-node-status');
    const files = this.app.vault.getMarkdownFiles().slice().sort((a,b) => a.path.localeCompare(b.path));
    root.createEl('h2', {text: 'Second Brain nodes'});
    root.createEl('p', {text: `${files.length.toLocaleString()} Markdown notes in this vault`});
    const repoFiles = files.filter(f => f.path.startsWith('Second Brain Projection/Repository Snapshots/Files/')).length;
    const repoHubs = files.filter(f => f.path.startsWith('Second Brain Projection/Repository Snapshots/Projects/')).length;
    if (repoFiles || repoHubs) root.createEl('p', {text: `${repoFiles.toLocaleString()} repository file notes · ${repoHubs.toLocaleString()} repository hubs`});
    const repoUpdates = files.filter(f => /^Second Brain Projection\/Repository Update \d{8}-\d{6}\/Projects\//.test(f.path)).length;
    if (repoUpdates) root.createEl('p', {text: `${repoUpdates.toLocaleString()} repository update project nodes · source links open dated snapshots`});
    if (repoUpdates) root.createEl('p', {text:'Update layers may overlap earlier project hubs; counts are graph nodes, not unique projects.', cls:'sb-note'});
    const memoryLayers = new Map();
    for (const file of files) {
      const match = /^Second Brain Projection\/Memory Snapshot(?: (\d{8}-\d{6}))?\/(Notes|Folders)\//.exec(file.path);
      if (!match) continue;
      const key = match[1] || 'legacy', counts = memoryLayers.get(key) || {notes:0,hubs:0};
      if (match[2] === 'Notes') counts.notes++; else counts.hubs++;
      memoryLayers.set(key, counts);
    }
    for (const [key, counts] of [...memoryLayers.entries()].sort(([a],[b]) => a === 'legacy' ? 1 : b === 'legacy' ? -1 : b.localeCompare(a))) {
      const label = key === 'legacy' ? 'Legacy memory layer' : `Memory snapshot ${key.slice(0,4)}-${key.slice(4,6)}-${key.slice(6,8)} ${key.slice(9,11)}:${key.slice(11,13)} UTC`;
      root.createEl('p', {text: `${label}: ${counts.notes.toLocaleString()} note nodes · ${counts.hubs.toLocaleString()} folder hubs`});
    }
    if (memoryLayers.size > 1) root.createEl('p', {text:'Snapshot layers overlap; their node counts are not unique memories.', cls:'sb-note'});
    const pdfPages = files.filter(f => f.path.startsWith('Second Brain Projection/Engineering PDFs/Pages/')).length;
    const pdfDocuments = files.filter(f => f.path.startsWith('Second Brain Projection/Engineering PDFs/Documents/')).length;
    if (pdfPages || pdfDocuments) root.createEl('p', {text: `${pdfDocuments.toLocaleString()} PDF documents · ${pdfPages.toLocaleString()} page notes`});
    const bookLayers = new Map();
    for (const file of files) {
      const match = /^Second Brain Projection\/Engineering Books (\d{8}-\d{6})\/Documents\//.exec(file.path);
      if (match) bookLayers.set(match[1], (bookLayers.get(match[1]) || 0) + 1);
    }
    for (const [key, count] of [...bookLayers.entries()].sort(([a],[b]) => b.localeCompare(a))) {
      const date = `${key.slice(0,4)}-${key.slice(4,6)}-${key.slice(6,8)} ${key.slice(9,11)}:${key.slice(11,13)} UTC`;
      root.createEl('p', {text: `Engineering documents ${date}: ${count.toLocaleString()} document nodes · pages open in Orion index`});
    }
    if (bookLayers.size > 1) root.createEl('p', {text:'Engineering snapshot layers may overlap; document nodes are not a unique document count.', cls:'sb-note'});
    const claudeBase = files.filter(f => f.path.startsWith('Second Brain Projection/Conversations/Claude Code Mac/')).length;
    const claudeUpdates = files.filter(f => /^Second Brain Projection\/Claude Code Update \d{8}-\d{6}\/Sessions\//.test(f.path)).length;
    if (claudeBase || claudeUpdates) root.createEl('p', {text: `Claude Code Mac: ${claudeBase.toLocaleString()} earlier session nodes · ${claudeUpdates.toLocaleString()} update session nodes`});
    if (claudeUpdates) root.createEl('p', {text:'Session update layers can overlap; counts are graph nodes, not a unique history total.', cls:'sb-note'});
    const snapshot = this.plugin.overview;
    if (snapshot) {
      root.createEl('p', {text: `Orion snapshot: ${snapshot.repository_file_notes.toLocaleString()} repository file notes; omitted from this overview vault.`});
      root.createEl('p', {text: `Dated ${snapshot.date} · filtered and partly recovered`, cls: 'sb-note'});
    }
    const checkIndex = root.createEl('button', {text:'Check current Orion index'});
    checkIndex.onclick = async () => { checkIndex.disabled = true; checkIndex.setText('Checking Orion index…'); await this.refreshIndexStatus(); this.render(); };
    if (this.indexStatus) {
      const s = this.indexStatus;
      root.createEl('p', {text:`Orion search: ${s.records.toLocaleString()} indexed records · ${s.available}/${s.registered} batches available · ${s.partial} recovered partial batches`});
      root.createEl('p', {text:`Checked ${s.checkedAt}. Filtered source records can include dependencies; they are not unique notes or visible graph nodes.`, cls:'sb-note'});
    } else if (this.indexError) root.createEl('p', {text:'Orion index status unavailable. The dated projection count above is unchanged.', cls:'sb-note'});
    root.createEl('p', {text: 'Graph filters, attachments, tags and unresolved links can make the visible graph count different.', cls: 'sb-note'});
    const search = root.createEl('input', {type: 'search', placeholder: 'Filter notes by name or path'});
    search.value = this.query;
    search.addEventListener('change', () => { this.query = search.value.trim(); this.page = 0; this.render(); });
    search.addEventListener('keydown', e => { if (e.key === 'Enter') { this.query = search.value.trim(); this.page = 0; this.render(); } });
    const filtered = files.filter(f => f.path.toLowerCase().includes(this.query.toLowerCase()));
    const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
    this.page = Math.min(this.page, pages - 1);
    root.createEl('p', {text: `${filtered.length.toLocaleString()} matching notes · page ${this.page + 1} of ${pages}`});
    const nav = root.createDiv({cls: 'sb-nav'});
    const prev = nav.createEl('button', {text: 'Previous'}); prev.disabled = this.page === 0;
    prev.onclick = () => { this.page--; this.render(); };
    const next = nav.createEl('button', {text: 'Next'}); next.disabled = this.page + 1 >= pages;
    next.onclick = () => { this.page++; this.render(); };
    const refresh = nav.createEl('button', {text: 'Refresh'}); refresh.onclick = () => this.render();
    const list = root.createEl('ul', {cls: 'sb-node-list'});
    for (const file of filtered.slice(this.page * PAGE_SIZE, (this.page + 1) * PAGE_SIZE)) {
      const item = list.createEl('li');
      const button = item.createEl('button', {text: file.path, cls: 'sb-node-button'});
      button.onclick = () => { this.selected = file.path; this.render(); };
    }
    if (this.selected) this.renderDetails(root, this.selected);
  }
  async refreshIndexStatus() {
    try {
      const health = await requestUrl({url:'http://127.0.0.1:8842/api/health', throw:false});
      if (health.status !== 200 || health.json?.service !== 'second-brain-workbench' || health.json?.search_api !== 2) throw Error('Workbench unavailable');
      const response = await requestUrl({url:'http://127.0.0.1:8842/api/search?q=repository&limit=1&source_id=orion-repositories', throw:false});
      if (response.status !== 200 || response.text.length > 2000000) throw Error('Search unavailable');
      const data = response.json, source = data?.sources?.find(x => x.id === 'orion-repositories');
      if (!source || source.status !== 'available' || ![source.note_count,source.registered_batches,source.available_batches,source.partial_batches].every(x => Number.isSafeInteger(x) && x >= 0) || source.available_batches > source.registered_batches || source.partial_batches > source.registered_batches || !Number.isFinite(Date.parse(data.generated_at))) throw Error('Invalid index status');
      this.indexStatus = {records:source.note_count, registered:source.registered_batches, available:source.available_batches, partial:source.partial_batches, checkedAt:new Date(data.generated_at).toLocaleString()};
      this.indexError = false;
    } catch { this.indexStatus = null; this.indexError = true; }
  }
  renderDetails(root, path) {
    const file = this.app.vault.getAbstractFileByPath(path);
    const section = root.createEl('section', {cls: 'sb-details'});
    section.createEl('h3', {text: 'Selected note'});
    if (!file || !file.stat) { section.createEl('p', {text: 'This note is no longer in the vault.'}); return; }
    section.createEl('p', {text: file.path});
    const open = section.createEl('button', {text: 'Open note'});
    open.onclick = () => this.app.workspace.getLeaf(false).openFile(file);
    const cache = this.app.metadataCache.getFileCache(file);
    section.createEl('p', {text: `Modified: ${new Date(file.stat.mtime).toLocaleString()} · Size: ${file.stat.size.toLocaleString()} bytes`});
    if (!cache) { section.createEl('p', {text: 'Metadata is not yet available in Obsidian’s index.'}); return; }
    const resolved = this.app.metadataCache.resolvedLinks || {};
    const unresolved = this.app.metadataCache.unresolvedLinks || {};
    const out = Object.entries(resolved[path] || {});
    const missing = Object.entries(unresolved[path] || {});
    const incoming = Object.entries(resolved).filter(([, targets]) => targets && targets[path]).map(([source, targets]) => [source, targets[path]]);
    const frontTags = cache.frontmatter && cache.frontmatter.tags;
    const tags = [...new Set([...(cache.tags || []).map(t => t.tag), ...(Array.isArray(frontTags) ? frontTags : typeof frontTags === 'string' ? [frontTags] : [])])];
    section.createEl('p', {text: `Outgoing linked notes: ${out.length} · Incoming linked notes: ${incoming.length} · Unresolved targets: ${missing.length}`});
    section.createEl('p', {text: `Tags: ${tags.length ? tags.join(', ') : 'none indexed'}`});
    section.createEl('p', {text: `Headings: ${(cache.headings || []).length} · Embeds: ${(cache.embeds || []).length}`});
    this.linkList(section, 'Outgoing links', out);
    this.linkList(section, 'Incoming links', incoming);
    this.linkList(section, 'Unresolved links', missing);
  }
  linkList(parent, label, entries) {
    const details = parent.createEl('details');
    details.createEl('summary', {text: `${label} (${entries.length})`});
    if (!entries.length) { details.createEl('p', {text: 'None indexed.'}); return; }
    const list = details.createEl('ul');
    for (const [name, count] of entries) list.createEl('li', {text: `${name} (${count})`});
  }
}
module.exports = class NodeStatusPlugin extends Plugin {
  async onload() {
    const data = await this.loadData();
    this.overview = data && data.coverage === 'hub_only_overview_not_full_graph' &&
      Number.isSafeInteger(data.repository_file_notes) && data.repository_file_notes >= 0 &&
      typeof data.date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(data.date) ? data : null;
    this.registerView(VIEW, leaf => new NodeStatusView(leaf, this));
    this.addCommand({id: 'open-node-status', name: 'Open node status', callback: () => this.activate()});
    this.addRibbonIcon('network', 'Open node status', () => this.activate());
  }
  async activate() {
    let leaf = this.app.workspace.getLeavesOfType(VIEW)[0];
    if (!leaf) { leaf = this.app.workspace.getRightLeaf(false); if (!leaf) return; await leaf.setViewState({type: VIEW, active: true}); }
    this.app.workspace.revealLeaf(leaf);
  }
};
