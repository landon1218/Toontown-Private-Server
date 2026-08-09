Paint.NET Plugin Source Notes
=============================

This folder is intentionally source-only / planning notes for the eventual compiled Paint.NET menu item.

Why no compiled ToontownUVPainter.dll in this v1 zip?
-----------------------------------------------------
A real Paint.NET 5.x effect plugin needs to be built on Windows against the Paint.NET plugin assemblies for the installed version. This container does not have Paint.NET or its SDK assemblies, so shipping a fake/untested DLL would be worse than useful.

What the compiled plugin should do in v2
---------------------------------------
Menu:
Effects -> Toontown -> BAM UV Painter

Behavior:
1. Ask for a .bam file.
2. Call Helper\find_texture.py to auto-detect the texture.
3. If not found, ask for a texture manually.
4. Call Helper\uv_extract.py to generate the transparent overlay PNG.
5. Add the overlay into the current Paint.NET document as a new layer.
6. Launch Helper\preview_live.py for the Panda3D hot-reload model preview.

The v1 helper already does steps 1-4 and 6. The one missing part is true Paint.NET layer injection, which should live inside the compiled plugin.
