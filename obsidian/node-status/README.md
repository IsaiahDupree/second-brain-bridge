# Second Brain Node Status

A local, on-demand Obsidian sidebar. Open it from the network ribbon icon or the command “Open node status”. It lists Markdown notes in the currently open vault, supports path filtering and pagination, and shows metadata and indexed links for a selected note. Refresh to re-read the current in-memory index. Counts are distinct linked targets, not link occurrences; each expanded entry shows its occurrence count.

The optional **Check current Orion index** button queries the existing loopback
workbench on this Mac and displays its checked repository-record and batch
counts. It runs only when clicked. These filtered records may include dependency
paths and partial batches; they are not the number of graph nodes or unique
owner-authored notes. If the workbench is unavailable the panel reports that
state instead of treating its older projection metadata as a current index.

The note total is not the count of graph nodes under arbitrary graph filters. Tags, attachments, unresolved targets and the graph's display settings can change what is shown. Counts and details depend on Obsidian's metadata index; newly changed files may take time to index. This plugin does not read note contents, make network requests, schedule background work, or invoke a model. Incoming links are computed from Obsidian's in-memory resolved-link index on selection. It does not aggregate other vaults.

Installation: copy this directory to the vault's `.obsidian/plugins/second-brain-node-status/`, then enable the plugin in Obsidian's Community plugins settings. Only enable code you trust. The plugin is local custom code, not a listing verified by Obsidian.
