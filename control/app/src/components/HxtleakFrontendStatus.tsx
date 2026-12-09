import { OdinTable, OdinTableRow, TitleCard } from '@dssg/odin-react';

import type { PacketInfo, SystemTree } from '../types';

const statusString = (value: number) => '0x' + value.toString(16).toUpperCase();

const yesNo = (value: boolean) => (value ? 'Yes' : 'No');

const sensorRows = (info: PacketInfo) => [
  {
    name: 'Board temperature', value: info.board_temp.toFixed(1),
    threshold: info.board_temp_threshold.toFixed(1), unit: '°C',
  },
  {
    name: 'Board humidity', value: info.board_humidity.toFixed(1),
    threshold: info.board_humidity_threshold.toFixed(1), unit: '%',
  },
  {
    name: 'Temperature probe 1', value: info.probe_temp_1.toFixed(1),
    threshold: info.probe_temp_1_threshold.toFixed(1), unit: '°C',
  },
  {
    name: 'Temperature probe 2', value: info.probe_temp_2.toFixed(1),
    threshold: info.probe_temp_2_threshold.toFixed(1), unit: '°C',
  },
  { name: 'Leak continuity', value: info.cont ? 'OK' : 'Error', threshold: '-', unit: '-' },
  { name: 'Leak detected', value: yesNo(info.leak_detected), threshold: '-', unit: '-' },
  { name: 'Fault', value: yesNo(info.fault), threshold: '-', unit: '-' },
  { name: 'Warning', value: yesNo(info.warning), threshold: '-', unit: '-' },
  { name: 'Sensor status', value: statusString(info.sensor_status), threshold: '-', unit: '-' },
];

const columns = {
  name: 'Parameter',
  value: 'Value',
  threshold: 'Threshold',
  unit: 'Unit',
};

const col_widths = {
  name: '55%',
  value: '15%',
  threshold: '15%',
  unit: '15%',
};

interface HxtleakFrontendStatusProps {
  state?: SystemTree;
}

const HxtleakFrontendStatus = ({ state }: HxtleakFrontendStatusProps) => {

  const rows = state?.packet_info ? sensorRows(state.packet_info) : [];

  return (
    <TitleCard title="Frontend sensors">
      <OdinTable columns={columns} widths={col_widths} hover>
        {rows.map((row) => (
          <OdinTableRow key={row.name} row={row} />
        ))}
      </OdinTable>
    </TitleCard>
  );
};

export default HxtleakFrontendStatus;
