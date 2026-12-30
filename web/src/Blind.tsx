import { useEffect, useRef } from "react";

export interface Sign { id: string; name: string; text: string }

/** The printed roll on the front of a bus. It turns from the old route to the new one. */
export function Blind({ sign }: { sign: Sign | null }) {
  const previous = useRef<Sign | null>(null);
  const from = previous.current?.id === sign?.id ? null : previous.current;
  useEffect(() => { previous.current = sign; }, [sign]);
  const leaf = (item: Sign) => <div className="leaf" key={item.id}><b>{item.name}</b><i>{item.text}</i></div>;
  return (
    <div className="window" aria-hidden="true">
      {sign && <div className={from ? "roll turning" : "roll"} key={sign.id}>{from && leaf(from)}{leaf(sign)}</div>}
    </div>
  );
}
