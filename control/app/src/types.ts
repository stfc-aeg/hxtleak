import type { ParamNode } from '@dssg/odin-react';

/** Decoded sensor packet from the leak detector frontend board (null until a packet arrives). */
export interface PacketInfo extends ParamNode {
  board_temp: number;
  board_temp_threshold: number;
  board_humidity: number;
  board_humidity_threshold: number;
  probe_temp_1: number;
  probe_temp_1_threshold: number;
  probe_temp_2: number;
  probe_temp_2_threshold: number;
  leak_detected: boolean;
  cont: boolean;
  fault: boolean;
  warning: boolean;
  sensor_status: number;
  checksum: number;
  eop: string;
}

/** State of a switched power outlet. */
export interface Outlet extends ParamNode {
  state: boolean;
  enabled: boolean;
}

/** The system subtree of the hxtleak adapter parameter tree. */
export interface SystemTree extends ParamNode {
  status: string;
  packet_info: PacketInfo | null;
  time_received: string;
  good_packets: number;
  bad_packets: number;
  outlets: {
    chiller: Outlet;
    daq: Outlet;
  };
  fault: boolean;
  warning: boolean;
}
