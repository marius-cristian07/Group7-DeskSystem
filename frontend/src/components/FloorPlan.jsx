import DeskTile from "./DeskTile.jsx";

function isPlaced(desk) {
  return desk.pos_x !== null && desk.pos_y !== null;
}

export default function FloorPlan({ desks, selectedId, onSelect }) {
  const placed = desks.filter(isPlaced);
  const unplaced = desks.filter((desk) => !isPlaced(desk));
  const columns = placed.reduce((max, desk) => Math.max(max, desk.pos_x + 1), 1);

  return (
    <section className="floor-plan" aria-label="Floor plan">
      {placed.length > 0 && (
        <div className="floor-grid" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}>
          {placed.map((desk) => (
            <DeskTile
              key={desk.desk_id}
              desk={desk}
              selected={desk.desk_id === selectedId}
              onSelect={onSelect}
              style={{ gridColumn: desk.pos_x + 1, gridRow: desk.pos_y + 1 }}
            />
          ))}
        </div>
      )}
      {unplaced.length > 0 && (
        <>
          <h3>Not placed</h3>
          <div className="floor-unplaced">
            {unplaced.map((desk) => (
              <DeskTile
                key={desk.desk_id}
                desk={desk}
                selected={desk.desk_id === selectedId}
                onSelect={onSelect}
              />
            ))}
          </div>
        </>
      )}
      {desks.length === 0 && <p>No desks found.</p>}
    </section>
  );
}
