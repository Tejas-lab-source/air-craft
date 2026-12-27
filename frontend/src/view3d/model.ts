// Shapes that we build ourselves. A graphics card does not free memory by itself, so every model
// can give back everything that it used.
import { Material, Mesh, Texture, type BufferGeometry, type Object3D } from "three";
import { useEffect, useMemo } from "react";

export interface Model {
  object: Object3D;
  dispose(): void;
}

/** Free the geometries, materials and textures of an object and all its parts. */
export function disposeAll(object: Object3D): void {
  object.traverse((part) => {
    const { geometry, material } = part as Partial<Mesh>;
    (geometry as BufferGeometry | undefined)?.dispose();
    for (const entry of [material ?? []].flat()) disposeMaterial(entry);
  });
}

function disposeMaterial(material: Material): void {
  const uniforms = "uniforms" in material ? Object.values(material.uniforms as object) : [];
  for (const { value } of uniforms as { value: unknown }[]) {
    if (value instanceof Texture) value.dispose();
  }
  material.dispose();
}

/** Build a model once and free it when it is not needed any more. */
export function useModel<T extends Model>(build: () => T): T {
  const model = useMemo(build, [build]);
  useEffect(() => () => model.dispose(), [model]);
  return model;
}
