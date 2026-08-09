Toontown UV Painter Helper - v1 Prototype
=========================================

What this does
--------------
This first prototype gives you the usable workflow right away:

1. Pick a Toontown/Panda3D .bam model.
2. The helper tries to auto-find the texture referenced by the BAM.
3. If it cannot find one, it asks you to point to the PNG manually.
4. It generates a transparent UV overlay PNG matching the texture size.
5. It opens the texture in Paint.NET.
6. It launches a Panda3D preview window that hot-reloads the texture when you save.

Important v1 limitation
-----------------------
This package does NOT include a compiled Paint.NET .dll yet. Paint.NET 5.x plugins must be compiled against the Paint.NET plugin assemblies on a Windows/.NET setup. I included source-only plugin notes, but the working v1 path is the helper launcher.

Install / run
-------------
1. Extract this folder anywhere, for example:
   B:\open-toontown-develop\tools\ToontownUVPainter

2. Double-click:
   Start_Toontown_UV_Painter.bat

3. Choose your BAM, for example:
   B:\open-toontown-develop\resources\phase_5\models\props\pumpkin_muffin.bam

4. If the texture is not auto-detected, choose:
   B:\open-toontown-develop\resources\phase_5\maps\pumpkin_muffin.png

5. The helper writes overlay files next to your texture, for example:
   pumpkin_muffin.uv_overlay.png
   pumpkin_muffin.uv_painter_session.json

6. Paint.NET opens the texture. Import the overlay as a layer:
   Layers -> Import From File... -> pumpkin_muffin.uv_overlay.png

7. Keep the Panda3D preview window open. Paint in Paint.NET and press Ctrl+S.
   The preview should refresh the texture automatically.

Recommended Paint.NET layer setup
---------------------------------
- Bottom layer: your real texture PNG.
- Top layer: *.uv_overlay.png.
- Set the UV overlay layer opacity lower if it is too strong.
- Hide/delete the UV overlay layer before saving your final in-game texture.

Your prefilled paths
--------------------
Paint.NET:
C:\Program Files\Paint.NET\PaintDotNet.exe

Panda3D Python:
B:\Panda3D-1.11.0-x64\python\python.exe

Toontown resources:
B:\open-toontown-develop\resources

Known-good test assets from your phase_5.zip
--------------------------------------------
B:\open-toontown-develop\resources\phase_5\models\props\pumpkin_muffin.bam
B:\open-toontown-develop\resources\phase_5\maps\pumpkin_muffin.png

B:\open-toontown-develop\resources\phase_5\models\props\gagshopsign.bam
B:\open-toontown-develop\resources\phase_5\maps\gagshopsign_texture.png

B:\open-toontown-develop\resources\phase_5\models\props\bottlerocket.bam
B:\open-toontown-develop\resources\phase_5\maps\rocket_gag_texture.png

Troubleshooting
---------------
If the preview window opens but the model is white:
- Make sure the selected texture PNG exists.
- Make sure the texture is assigned by the helper in the preview window.
- Try manually selecting the texture instead of relying on auto-detect.

If the UV overlay is upside-down:
- Open Helper\config.json.
- Change "flip_v": true to "flip_v": false.
- Run the helper again.

If the helper cannot load the BAM:
- Confirm the BAM opens in your Toontown/Panda3D environment.
- Confirm B:\Panda3D-1.11.0-x64\python\python.exe exists.
- Confirm B:\open-toontown-develop\resources exists.

