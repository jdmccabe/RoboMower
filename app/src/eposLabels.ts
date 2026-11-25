export const eposStateLabels:Record<string,Record<string,string>>={
  gps_fix:{
    no_fix:'No GPS fix',dead_reackoning:'Dead reckoning','2d_fix':'2D GPS fix','3d_fix':'3D GPS fix',
    gps_dead_reackoning:'GPS with dead reckoning',time_only:'Time only',
  },
  rtk_solution:{no_fix:'No RTK fix',float:'RTK float',fix:'RTK fixed'},
  cloud_enabled:{no:'Disabled',yes:'Enabled'},
  cloud_connection:{
    not_connected:'Disconnected',no_communication_channel:'No communication channel',connecting:'Connecting',connected:'Connected',
  },
  cloud_state:{
    disabled:'Disabled',inactive:'Inactive',wants_correction_data:'Requesting correction data',wants_assist_data:'Requesting assistance data',
  },
  cloud_service_status:{
    unknown:'Unknown',ok:'OK',ipr_invalid:'Invalid IPR',no_subscription:'No subscription',no_position:'No position',
    no_connection_to_data_provider:'No connection to data provider',unable_to_calculate_tile_node:'Unable to calculate tile node',
    reference_station_not_connected:'Reference station disconnected',
  },
  reference_available:{no:'Unavailable',yes:'Available'},
  reference_channel:{rtcm_over_radio868:'RTCM over radio',rtcm_over_robotics_protocol:'RTCM over robotics protocol'},
}
