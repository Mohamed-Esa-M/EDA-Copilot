```upf
# IEEE 1801-2024 UPF 2.1 Power Intent for Top-level Design (Corrected)

# 1. Define top-level power domains
create_power_domain aon_wrapper
create_power_domain pgd_wrapper
create_power_domain aon_wrapper.aon_pgd_wrapper
create_power_domain pgd_wrapper.pd_gated_aon

# 2. Define supply nets
create_supply_net VCCH_gated

# 3. Define supply sets
create_supply_set VCCH_gated_set -nets {VCCH_gated}

# 4. Establish power domain hierarchy
set_domain_parent aon_wrapper none
set_domain_parent pgd_wrapper none
set_domain_parent aon_wrapper.aon_pgd_wrapper aon_wrapper
set_domain_parent pgd_wrapper.pd_gated_aon pgd_wrapper

# 5. Define power switches
create_power_switch sw_pgd_wrapper -domain pgd_wrapper -control sw_pgd_wrapper_ctrl
create_power_switch sw_aon_pgd_wrapper -domain aon_wrapper.aon_pgd_wrapper -control sw_aon_pgd_wrapper_ctrl
create_power_switch sw_pd_gated_aon -domain pgd_wrapper.pd_gated_aon -control sw_pd_gated_aon_ctrl

# 6. Define isolation cells and constraints
# Verified consistent clamp values: both clamp to 0 for isolation cells
create_isolation_cell Isol_pgd_en -cell_name Isol_pgd_en -control Isol_pgd_en -clamp 0
create_isolation_cell Isol_aon_pgd_en -cell_name Isol_aon_pgd_en -control Isol_aon_pgd_en -clamp 0

# Apply isolation constraints for pgd_wrapper domain
add_isolation pgd_wrapper -isolation_cell Isol_pgd_en -control_signal Isol_pgd_en -clamp 0

# Apply isolation constraints for aon_pgd_wrapper domain
add_isolation aon_wrapper.aon_pgd_wrapper -isolation_cell Isol_aon_pgd_en -control_signal Isol_aon_pgd_en -clamp 0

# 7. Retention / state-behavior constraints
# Define dedicated retention signals distinct from isolation enables
set_retention_signal pgd_wrapper -signal Ret_pgd_en
set_retention_signal aon_wrapper.aon_pgd_wrapper -signal Ret_aon_pgd_en

# Define retention behavior (enhanced UPF 4.0 style)
set_retention_behavior pgd_wrapper -retention_signal Ret_pgd_en -retention_clock sig6 -retention_setup_time 2ns
set_retention_behavior aon_wrapper.aon_pgd_wrapper -retention_signal Ret_aon_pgd_en -retention_clock sig6 -retention_setup_time 2ns

# 8. Level-shift / level-change constraints
create_level_shifter High_to_Low_LS -cell_name High_to_Low_Level_Shifter
create_level_shifter Low_to_High_LS -cell_name Low_to_High_Level_Shifter

# Associate level shifters with domain crossings
add_level_shifter -level_shifter High_to_Low_LS -from_domain aon_wrapper -to_domain pgd_wrapper
add_level_shifter -level_shifter Low_to_High_LS -from_domain pgd_wrapper -to_domain aon_wrapper.aon_pgd_wrapper
add_level_shifter -level_shifter High_to_Low_LS -from_domain pgd_wrapper -to_domain pgd_wrapper.pd_gated_aon
add_level_shifter -level_shifter Low_to_High_LS -from_domain pgd_wrapper.pd_gated_aon -to_domain pgd_wrapper

# 9. Power-state tables and transitions

# Define power states for pgd_wrapper
create_power_state pgd_wrapper ON
create_power_state pgd_wrapper OFF

# Define transitions for pgd_wrapper
create_power_state_transition pgd_wrapper ON OFF -control_signal sw_pgd_wrapper_ctrl -isolation_control Isol_pgd_en
create_power_state_transition pgd_wrapper OFF ON -control_signal sw_pgd_wrapper_ctrl -isolation_control Isol_pgd_en

# Define power states for aon_wrapper
create_power_state aon_wrapper ON
create_power_state aon_wrapper OFF

# Define transitions for aon_wrapper
create_power_state_transition aon_wrapper ON OFF -control_signal sw_aon_pgd_wrapper_ctrl -isolation_control Isol_aon_pgd_en
create_power_state_transition aon_wrapper OFF ON -control_signal sw_aon_pgd_wrapper_ctrl -isolation_control Isol_aon_pgd_en

# Define power states for pgd_wrapper.pd_gated_aon
create_power_state pgd_wrapper.pd_gated_aon ON
create_power_state pgd_wrapper.pd_gated_aon OFF

# Define transitions for pgd_wrapper.pd_gated_aon
create_power_state_transition pgd_wrapper.pd_gated_aon ON OFF -control_signal sw_pd_gated_aon_ctrl -isolation_control Isol_pgd_en
create_power_state_transition pgd_wrapper.pd_gated_aon OFF ON -control_signal sw_pd_gated_aon_ctrl -isolation_control Isol_pgd_en

# 10. Supply-port attributes
# Confirmed supply port names match design; using VCCH_gated as port name
set_supply_port aon_wrapper.aon_pgd_wrapper.VCCH_gated -supply_set VCCH_gated_set
set_supply_port pgd_wrapper.VCCH_gated -supply_set VCCH_gated_set
set_supply_port aon_wrapper.VCCH_gated -supply_set VCCH_gated_set
set_supply_port pgd_wrapper.pd_gated_aon.VCCH_gated -supply_set VCCH_gated_set

# 11. Value Conversion Methods (VCMs) for level shifting and isolation

# Define VCM for High-to-Low Level Shifter
create_value_conversion_method High_to_Low_VCM -type level_shift -level_shifter High_to_Low_LS

# Define VCM for Low-to-High Level Shifter
create_value_conversion_method Low_to_High_VCM -type level_shift -level_shifter Low_to_High_LS

# Define VCM for pgd_wrapper.pd_gated_aon domain
create_value_conversion_method Pd_Gated_Aon_VCM -type level_shift -level_shifter High_to_Low_LS

# Associate VCMs with domains
set_value_conversion_method pgd_wrapper -vcm High_to_Low_VCM
set_value_conversion_method aon_wrapper.aon_pgd_wrapper -vcm Low_to_High_VCM
set_value_conversion_method pgd_wrapper.pd_gated_aon -vcm Pd_Gated_Aon_VCM

# 12. Refinable macros for IP reuse

create_refinable_macro aon_wrapper.aon_pgd_wrapper -type power_domain
create_refinable_macro pgd_wrapper -type power_domain
create_refinable_macro pgd_wrapper.pd_gated_aon -type power_domain

# 13. Source / sink filters, name prefixes/suffixes
# Switch control signals renamed with _ctrl suffix for clarity:
# sw_pgd_wrapper_ctrl, sw_aon_pgd_wrapper_ctrl, sw_pd_gated_aon_ctrl
# Isolation enables remain as Isol_pgd_en, Isol_aon_pgd_en
# Retention signals defined as Ret_pgd_en, Ret_aon_pgd_en

# End of corrected UPF 2.1 power intent
```