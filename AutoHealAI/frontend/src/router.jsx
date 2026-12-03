import { useCallback, useEffect, useState } from 'react';

export function parseLocation() {
  const rawPath = window.location.pathname || '/';
  const cleanPath = rawPath === '/' ? '/overview' : rawPath.replace(/\/+$/, '');
  const search = new URLSearchParams(window.location.search);
  return { pathname: cleanPath, search };
}

export function useAppRouter() {
  const [route, setRoute] = useState(parseLocation);

  useEffect(() => {
    const onPopState = () => setRoute(parseLocation());
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  const navigate = useCallback((to) => {
    if (!to) return;
    if (window.location.pathname + window.location.search !== to) {
      window.history.pushState({}, '', to);
      setRoute(parseLocation());
      window.scrollTo({ top: 0, behavior: 'auto' });
    }
  }, []);

  return { pathname: route.pathname, search: route.search, navigate };
}

export function matchRoute(pathname) {
  const segments = pathname.split('/').filter(Boolean);
  const section = segments[0] || 'overview';
  const param = segments[1] ? decodeURIComponent(segments[1]) : null;
  return { section, param };
}

