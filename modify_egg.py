#!/usr/bin/env python
"""
Tool to properly add a PNG texture to an egg model.
This script modifies the egg file to attach the texture to the BATTLE_Menu_expanded polygon.
"""

import re
import os

def modify_egg_file(egg_path, texture_path, node_name="BATTLE_Menu_expanded"):
    """
    Modify an egg file to attach a PNG texture to a specific node.
    
    Args:
        egg_path: Path to the egg file
        texture_path: Path to the PNG texture file
        node_name: Name of the node to attach the texture to
    """
    print(f"Modifying egg file: {egg_path}")
    print(f"Attaching texture: {texture_path}")
    
    # Read the egg file
    with open(egg_path, 'r') as f:
        content = f.read()
    
    # Get the texture filename from the path
    texture_filename = os.path.basename(texture_path)
    
    # Find the BATTLE_Menu_expanded node and modify its polygons
    # We need to find each polygon within the node
    node_pattern = f'<Group> {node_name} {{\s*<Scalar> alpha {{ dual }}\s*<Polygon> {{\s*<VertexRef> {{.*?}}\s*}}'
    
    # Find all polygons within the BATTLE_Menu_expanded node
    polygons = re.findall(node_pattern, content, re.DOTALL)
    
    if not polygons:
        print(f"Warning: Could not find node '{node_name}' in the egg file.")
        print("The egg file structure might have changed.")
        return
    
    # Replace each polygon with a textured version
    for i, polygon in enumerate(polygons):
        # Add texture element to the polygon
        new_polygon = polygon + f'\n            <Texture> {{ {texture_filename} }}'
        # Replace in content
        content = content.replace(polygon, new_polygon)
    
    # Write the modified content back to the file
    with open(egg_path, 'w') as f:
        f.write(content)
    
    print(f"Successfully modified {egg_path}")
    print(f"Texture '{texture_filename}' attached to node '{node_name}'")

def main():
    # Paths
    egg_path = "B:/open-toontown-develop/anim_work/battle_gui.egg"
    texture_path = "B:/open-toontown-develop/resources/phase_3.5/maps/BATTLE_Menu_expanded.png"
    node_name = "BATTLE_Menu_expanded"
    
    # Check if files exist
    if not os.path.exists(egg_path):
        print(f"Error: Egg file not found at {egg_path}")
        return
    
    if not os.path.exists(texture_path):
        print(f"Error: Texture file not found at {texture_path}")
        return
    
    # Modify the egg file
    modify_egg_file(egg_path, texture_path, node_name)
    
    print("\nDone! The egg file now has the PNG texture attached.")

if __name__ == "__main__":
    main()
