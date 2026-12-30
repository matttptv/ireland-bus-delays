import { useState } from "react";

export interface Sign { id: string; name: string; text: string }

/** The printed roll on the front of a bus. It turns from the old route to the new one. */
export function Blind({ sign }: { sign: Sign | null }) {
  const [turn, setTurn] = useState<{ to: Sign | null; from: Sign | null }>({ to: sign, from: null });
  if (sign?.id !== turn.to?.id) setTurn({ to: sign, from: turn.to });
  const leaf = (item: Sign) => <div className="leaf" key={item.id}><b>{item.name}</b><i>{item.text}</i></div>;
  return (
    <div className="window" aria-hidden="true">
      {sign && <div className={turn.from ? "roll turning" : "roll"} key={sign.id}>{turn.from && leaf(turn.from)}{leaf(sign)}</div>}
    </div>
  );
}
