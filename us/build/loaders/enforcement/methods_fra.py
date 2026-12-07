"""Describe citation methods for railroad enforcement actions."""
from pathlib import Path
from us.build.resources import configured_path, required_path
METHODS = [('charge.cfr_method', 'family_multi_part', 'FRA family code (the violation-type suffix of the case number) that maps to several CFR parts (HMT, SA); the charge carries no part, every part is a row of fra_case_link with basis family_code'), ('charge.cfr_method', 'family_not_mapped', 'FRA family code with no CFR part (EO, an emergency order, or a code in no legend)'), ('charge.cfr_method', 'no_family_code', 'the FRA report prints no family code for this case (three FY2015 cases, two FY2018 individual cases)')]
