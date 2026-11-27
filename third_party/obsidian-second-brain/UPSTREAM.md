# Upstream graph extractor

Source: https://github.com/eugeniughelbur/obsidian-second-brain
Revision: bca5961e4b60eefd90a6e0c0f44cf3fe9aaf3cbc
License: MIT (see LICENSE). Original files are unmodified.

Only the graph extractor and its two direct Python dependencies are vendored.
The complete upstream skill failed this workspace's resource-placement audit
because unrelated video and audio workflows can encode on the Mac. It is not
installed or enabled. The adapter limits this extractor to ten explicit notes;
whole-vault extraction must be routed through an authenticated Orion job.
