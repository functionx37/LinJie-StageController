# Third-party notices

The danmaku and keyword raffle migration is based on the behavior and design of
the local `koishi-plugin-danmaku-board` project. The desktop raffle display
embeds the original project's compiled OBS raffle renderer and styles. The
original plugin's MIT license is retained below.

QQ emoji assets are migrated from that local project's `public/qq_emoji`
collection, identified there as sourced from QFace, and resized for offline
static display. QQ artwork belongs to its respective rights holders.

Additional media decoding uses PyAV, Pillow, and pillow-heif. Distribution
license files for these components, Qt/PySide6, and their included libraries
are copied to the Windows package's `licenses/` directory.

PowerPoint automation uses pywin32. Live slideshow capture uses windows-capture
(MIT), which includes the Windows Graphics Capture bridge and uses NumPy and
OpenCV. Their distribution licenses are included with the Windows package.

## koishi-plugin-danmaku-board

MIT License

Copyright (c) 2025 HuanCheng65

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
