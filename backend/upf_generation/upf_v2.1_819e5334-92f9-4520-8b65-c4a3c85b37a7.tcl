```upf
# IEEE 1801-2024 UPF 2.1 code for aon_wrapper power domain hierarchy

# 1. Define top-level power domain
create_power_domain -name aon_wrapper -top

# 2. Define supply nets for each domain (assuming shared supply net for simplicity)
create_supply_net -name VCCH_gated

# 3. Create supply sets
create_supply_set -name sup_set_VCCH_gated -nets {VCCH_gated}

# 4. Establish power domain hierarchy
create_power_domain -name pgd_wrapper -parent aon_wrapper
create_power_domain -name aon_pgd_wrapper -parent aon_wrapper

# 5. Define power switches with consistent control signal naming
create_power_switch -name sw_pgd_wrapper \
  -control pgd_wrapper_pwr_ctrl \
  -power_on_state on \
  -power_domain pgd_wrapper \
  -supply_set sup_set_VCCH_gated

create_power_switch -name sw_aon_pgd_wrapper \
  -control aon_pgd_wrapper_pwr_ctrl \
  -power_on_state on \
  -power_domain aon_pgd_wrapper \
  -supply_set sup_set_VCCH_gated

# 6. Isolation constraints with clamps and consistent control signal naming
create_isolation -name isol_pgd_wrapper \
  -domain pgd_wrapper \
  -control isol_pgd_en \
  -isolation_cell isol_cell_pgd \
  -clamp 0

create_isolation -name isol_aon_pgd_wrapper \
  -domain aon_pgd_wrapper \
  -control isol_aon_pgd_en \
  -isolation_cell isol_cell_aon_pgd \
  -clamp 1

# 7. Retention / state-behavior constraints with consistent control signal naming
create_retention -name retention_pgd_wrapper \
  -domain pgd_wrapper \
  -control pgd_wrapper_ret_ctrl \
  -state_signal pgd_wrapper_ret_state

create_retention -name retention_aon_pgd_wrapper \
  -domain aon_pgd_wrapper \
  -control aon_pgd_wrapper_ret_ctrl \
  -state_signal aon_pgd_wrapper_ret_state

# 8. Level-shift / level-change constraints
create_level_shifter -name lvlsh_high_to_low \
  -from aon_wrapper \
  -to pgd_wrapper \
  -cell lvlsh_h2l_cell

create_level_shifter -name lvlsh_low_to_high \
  -from pgd_wrapper \
  -to aon_wrapper \
  -cell lvlsh_l2h_cell

# 9. Power-state tables and transitions with complete control signals
create_power_state_table -name pd_gated_aon_pst \
  -domain aon_wrapper \
  -states {ON OFF RETENTION} \
  -transitions {ON->OFF OFF->ON ON->RETENTION RETENTION->ON} \
  -control_signals {pgd_wrapper_pwr_ctrl aon_pgd_wrapper_pwr_ctrl isol_pgd_en isol_aon_pgd_en pgd_wrapper_ret_ctrl aon_pgd_wrapper_ret_ctrl}

# 10. Supply-port attributes with voltage levels and power port attributes
set_supply_port -domain aon_wrapper -port {vdd_aon vss_aon} -supply_set sup_set_VCCH_gated -voltage 1.0 -power_port true
set_supply_port -domain pgd_wrapper -port {vdd_pgd vss_pgd} -supply_set sup_set_VCCH_gated -voltage 1.0 -power_port true
set_supply_port -domain aon_pgd_wrapper -port {vdd_aon_pgd vss_aon_pgd} -supply_set sup_set_VCCH_gated -voltage 1.0 -power_port true

# 11. Value Conversion Methods (VCMs) including top domain conversions
create_value_conversion_method -name vcm_aon_to_pgd \
  -from_domain aon_wrapper \
  -to_domain pgd_wrapper \
  -table {0->0 1->1 X->X}

create_value_conversion_method -name vcm_pgd_to_aon \
  -from_domain pgd_wrapper \
  -to_domain aon_wrapper \
  -table {0->0 1->1 X->X}

create_value_conversion_method -name vcm_aon_to_aon_pgd \
  -from_domain aon_wrapper \
  -to_domain aon_pgd_wrapper \
  -table {0->0 1->1 X->X}

create_value_conversion_method -name vcm_aon_pgd_to_aon \
  -from_domain aon_pgd_wrapper \
  -to_domain aon_wrapper \
  -table {0->0 1->1 X->X}

create_value_conversion_method -name vcm_pgd_to_aon_pgd \
  -from_domain pgd_wrapper \
  -to_domain aon_pgd_wrapper \
  -table {0->0 1->1 X->X}

create_value_conversion_method -name vcm_aon_pgd_to_pgd \
  -from_domain aon_pgd_wrapper \
  -to_domain pgd_wrapper \
  -table {0->0 1->1 X->X}

# 12. Refinable macros for IP reuse
create_refinable_macro -name pgd_wrapper_macro -domain pgd_wrapper
create_refinable_macro -name aon_pgd_wrapper_macro -domain aon_pgd_wrapper

# 13. Source / sink filters, name prefixes/suffixes
set_name_prefix -domain pgd_wrapper -prefix pgd_wrapper_
set_name_prefix -domain aon_pgd_wrapper -prefix aon_pgd_wrapper_
set_signal_filter -domain aon_wrapper -signals {sig6} -filter_type include

# 14. Isolation insertion points (explicit isolation cell instances)
# Assuming isolation cells are instantiated by name in design; specify insertion points if required
# Example (uncomment and modify as needed):
# create_isolation_insertion -name isol_insert_pgd -isolation isol_pgd_wrapper -location {aon_wrapper.pgd_wrapper}
# create_isolation_insertion -name isol_insert_aon_pgd -isolation isol_aon_pgd_wrapper -location {aon_wrapper.aon_pgd_wrapper}

# End of UPF 2.1 code
```