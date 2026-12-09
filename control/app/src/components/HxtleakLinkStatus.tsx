import { OdinTable, OdinTableRow, TitleCard } from '@dssg/odin-react';

import type { SystemTree } from '../types';

const columns = {
  name: 'Name',
  value: 'Value',
};

const col_widths = {
  name: '25%',
  value: '75%',
};

interface HxtleakLinkStatusProps {
  state?: SystemTree;
}

const HxtleakLinkStatus = ({ state }: HxtleakLinkStatusProps) => {

  const rows = state ? [
    { name: 'Receive status', value: state.status },
    { name: 'Packets decoded', value: state.good_packets },
    { name: 'Packet errors', value: state.bad_packets },
    { name: 'Last receive', value: state.time_received },
  ] : [];

  return (
    <TitleCard title="Link status">
      <OdinTable columns={columns} header={false} widths={col_widths} hover>
        {rows.map((row) => (
          <OdinTableRow key={row.name} row={row} />
        ))}
      </OdinTable>
    </TitleCard>
  );
};

export default HxtleakLinkStatus;
