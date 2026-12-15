// Determine the viewer loader from a file URL, ignoring query and fragment.
export function modelFormat(url) {
    try {
        const pathname = new URL(url, 'https://viewer.invalid/').pathname.toLowerCase();
        if (pathname.endsWith('.glb') || pathname.endsWith('.gltf')) return 'gltf';
        if (pathname.endsWith('.obj')) return 'obj';
        if (pathname.endsWith('.fbx')) return 'fbx';
    } catch (_) {
        return null;
    }
    return null;
}
