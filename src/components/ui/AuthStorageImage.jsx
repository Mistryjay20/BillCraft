import { useEffect, useState } from 'react';
import { fetchAuthorizedFileBlob } from '../../services/api.js';

export function AuthStorageImage({ src, alt = 'Image', className = '', style }) {
  const [resolvedUrl, setResolvedUrl] = useState('');
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setFailed(false);
    if (!src) {
      setResolvedUrl('');
      return;
    }
    const str = String(src);
    if (!str.startsWith('/api/v1/files/')) {
      setResolvedUrl(str);
      return;
    }

    let active = true;
    let objectUrl = '';
    fetchAuthorizedFileBlob(str)
      .then((blob) => {
        if (!active) return;
        objectUrl = URL.createObjectURL(blob);
        setResolvedUrl(objectUrl);
      })
      .catch(() => {
        if (active) setFailed(true);
      });

    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [src]);

  if (!src || failed) {
    return (
      <div
        style={style}
        className={`flex items-center justify-center bg-slate-100 border border-slate-200 text-[10px] text-slate-400 ${className}`}
      >
        {failed ? 'Unavailable' : 'No image'}
      </div>
    );
  }

  if (!resolvedUrl) {
    return <div style={style} className={`bg-slate-100 animate-pulse ${className}`} />;
  }

  return (
    <img
      src={resolvedUrl}
      alt={alt}
      referrerPolicy="no-referrer"
      style={style}
      className={className}
    />
  );
}
