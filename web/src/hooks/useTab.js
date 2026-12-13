import { useCallback } from "react";
import { useSearchParams } from "react-router-dom";

/**
 * The open section of a dashboard, kept in the address (?tab=...), so Refresh and the Back button work.
 * ids: the sections that exist, the first one is the start page.
 */
export function useTab(ids) {
  const [params, setParams] = useSearchParams();
  const wanted = params.get("tab");
  const tab = ids.includes(wanted) ? wanted : ids[0];
  const go = useCallback(
    (id) => {
      setParams(id === ids[0] ? {} : { tab: id });
      window.scrollTo({ top: 0 });
    },
    [setParams, ids[0]] // eslint-disable-line react-hooks/exhaustive-deps
  );
  return [tab, go];
}
