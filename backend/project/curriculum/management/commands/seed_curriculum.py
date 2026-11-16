"""
Management command to seed Trinity Aviation Academy curriculum dataset.
Populates 24 subjects (6 Part-145 courses, 18 Part-66 modules), 25 books, and 25 notes.
Strictly decontaminated: zero recertification fields or logic.
"""

from decimal import Decimal
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction

from project.curriculum.models import (
    Book,
    Note,
    Subject,
    SubjectCategory,
    SubjectStatus,
)

CURRICULUM_SEED_DATA = [   {   'books': [   {   'file_name': 'SMS_HF_Combined_Syllabus.pdf',
                         'file_size': '19.5 MB',
                         'format': 'PDF (upload)',
                         'pages': 230,
                         'title': 'Integrated SMS & HF Training Syllabus & Reg (EU) 2021/1963'},
                     {   'file_name': 'ICAO_Doc9859_SMM.pdf',
                         'file_size': '14.2 MB',
                         'format': 'PDF (upload)',
                         'pages': 180,
                         'title': 'ICAO Doc 9859 Safety Management Manual (SMM)'}],
        'category': 'course',
        'code': 'EASA-SMS-HF',
        'description': 'Integrated SMS and HF initial qualification course fulfilling Regulation (EU) 2021/1963 and '
                       'Part 145.A.30(e). Safety risk management, human error mechanisms, and fatigue risk management.',
        'duration': '28 Hours',
        'icon': 'ShieldCheck',
        'notes': [   {   'content': 'Safety Policy and Objectives, Safety Risk Management, Safety Assurance, and '
                                    'Safety Promotion in maintenance environments.',
                         'order': 1,
                         'read_time': '15 min',
                         'title': 'The 4 Pillars of ICAO Safety Management'},
                     {   'content': 'Analyzing human error precursors (Distraction, Complacency, Fatigue, Pressure) '
                                    'and establishing non-punitive reporting lines.',
                         'order': 2,
                         'read_time': '18 min',
                         'title': 'The Dirty Dozen & Just Culture in Hangar Operations'}],
        'price': '349',
        'status': 'Active',
        'subcategory': 'EASA PART-145 & PART-M',
        'title': 'Safety Management System + Human Factor (SMS + HF) Initial Course'},
    {   'books': [   {   'file_name': 'EASA_FTS_Phase2_Standard.pdf',
                         'file_size': '11.8 MB',
                         'format': 'PDF (upload)',
                         'pages': 140,
                         'title': 'EASA FTS Phase 2 Airworthiness Directives & CDCCL'}],
        'category': 'course',
        'code': 'EASA-FTS-PH2',
        'description': 'Phase 2 Fuel Tank Safety training in accordance with Appendix IV to AMC 145.A.30(e). CDCCL '
                       'requirements, flammability reduction systems, and explosion prevention protocols.',
        'duration': '12 Hours',
        'icon': 'Plane',
        'notes': [   {   'content': 'CDCCL task identification, lightning protection bonding straps, and spark source '
                                    'prevention in fuel zones.',
                         'order': 1,
                         'read_time': '14 min',
                         'title': 'Critical Design Configuration Control Limitations (CDCCL)'}],
        'price': '249',
        'status': 'Active',
        'subcategory': 'EASA PART-145 & PART-M',
        'title': 'Fuel Tank Safety (FTS) Initial Course'},
    {   'books': [   {   'file_name': 'EWIS_AMC20_22_Guide.pdf',
                         'file_size': '18.4 MB',
                         'format': 'PDF (upload)',
                         'pages': 210,
                         'title': 'AMC 20-22 EWIS Technical Standard and Inspection Manual'}],
        'category': 'course',
        'code': 'EASA-EWIS-TG',
        'description': 'Comprehensive EWIS training per AMC 20-22 Target Groups 1 & 2. Zonal inspection, wire '
                       'degradation mechanisms, contamination protection, and clamping practices.',
        'duration': '14 Hours',
        'icon': 'Zap',
        'notes': [   {   'content': 'Minimum 50 mm clearance from hydraulic/fuel lines, drip loops, and swarf '
                                    'contamination control.',
                         'order': 1,
                         'read_time': '15 min',
                         'title': 'Clean-as-you-go Policy & Wire Bundle Separation'}],
        'price': '249',
        'status': 'Active',
        'subcategory': 'EASA PART-145 & PART-M',
        'title': 'Electrical Wiring Interconnect System Initial Course'},
    {   'books': [   {   'file_name': 'CFM56_5B_Technical_Manual.pdf',
                         'file_size': '28.0 MB',
                         'format': 'PDF (upload)',
                         'pages': 310,
                         'title': 'CFM 56-5B Line Maintenance & Engine Familiarisation'}],
        'category': 'course',
        'code': 'CFM-56-FAM',
        'description': 'Line maintenance familiarisation for the CFM 56-5B high-bypass turbofan powerplant. '
                       'Dual-channel FADEC, airflow control, lubrication, ignition, and fuel metering systems.',
        'duration': '24 Hours',
        'icon': 'Cpu',
        'notes': [   {   'content': 'Dual ECU channels A & B, active clearance control, variable stator vanes, and '
                                    'transient bleed valves.',
                         'order': 1,
                         'read_time': '18 min',
                         'title': 'FADEC Dual-Channel ECU Architecture & ACC Casings'}],
        'price': '320',
        'status': 'Active',
        'subcategory': 'EASA PART-145 & PART-M',
        'title': 'CFM 56-5B Engine Technical Familiarisation'},
    {   'books': [   {   'file_name': 'Aircraft_Handling_Towing_Procedures.pdf',
                         'file_size': '10.5 MB',
                         'format': 'PDF (upload)',
                         'pages': 120,
                         'title': 'IATA AHM Ground Operations & Aircraft Towing Standard'}],
        'category': 'course',
        'code': 'AIR-HD-OPS',
        'description': 'Ground servicing, aircraft towing, pushback, marshaling, mooring, jacking, and ramp safety '
                       'procedures in adherence to IATA AHM regulations.',
        'duration': '10 Hours',
        'icon': 'Navigation',
        'notes': [   {   'content': 'Hydraulic steering depressurization, maximum turn angles, wing-walker duties, and '
                                    'emergency stop hand signals.',
                         'order': 1,
                         'read_time': '12 min',
                         'title': 'Towing Shear Pins & Steering Bypass Pin Protocols'}],
        'price': '180',
        'status': 'Active',
        'subcategory': 'EASA PART-145 & PART-M',
        'title': 'Aircraft Handling Course'},
    {   'books': [   {   'file_name': 'Train_The_Trainer_Aviation_Handbook.pdf',
                         'file_size': '16.0 MB',
                         'format': 'PDF (upload)',
                         'pages': 190,
                         'title': 'EASA Part-147 Instructor Competency & Instructional Design'}],
        'category': 'course',
        'code': 'EASA-TTT-147',
        'description': 'Instructional techniques and pedagogical methodologies for EASA Part-147 theoretical and '
                       'practical instructors. Lesson design, questioning strategies, assessment design, and '
                       'regulatory compliance.',
        'duration': '32 Hours',
        'icon': 'Users',
        'notes': [   {   'content': 'Andragogy principles, Bloom taxonomy for cognitive and psychomotor skills, and '
                                    'objective multiple-choice question authoring.',
                         'order': 1,
                         'read_time': '16 min',
                         'title': 'Adult Learning Principles & Formative Assessment in Aviation'}],
        'price': '380',
        'status': 'Active',
        'subcategory': 'EASA PART-145 & PART-M',
        'title': 'Train the Trainer'},
    {   'books': [   {   'file_name': 'EASA_Part66_Module01_Mathematics.pdf',
                         'file_size': '14.5 MB',
                         'format': 'PDF (upload)',
                         'pages': 190,
                         'title': 'EASA Part-66 Module 1: Mathematics Text & Worksheets'}],
        'category': 'module',
        'code': 'PART66-M01',
        'description': 'Arithmetic, Algebra, and Geometry for aircraft maintenance technicians according to EASA Part '
                       '66 Appendix I syllabus.',
        'duration': '35 Hours',
        'icon': 'Calculator',
        'notes': [   {   'content': 'Sine, Cosine, Tangent, and vector resolution for lift, drag, and crosswind '
                                    'calculations.',
                         'order': 1,
                         'read_time': '15 min',
                         'title': 'Trigonometric Functions in Aviation Navigation'}],
        'price': '199',
        'status': 'Active',
        'subcategory': 'EASA PART 66 - MODULES',
        'title': 'Module 1: Mathematics'},
    {   'books': [   {   'file_name': 'EASA_Part66_Module02_Physics.pdf',
                         'file_size': '16.8 MB',
                         'format': 'PDF (upload)',
                         'pages': 220,
                         'title': 'EASA Part-66 Module 2: Physics for AME'}],
        'category': 'module',
        'code': 'PART66-M02',
        'description': 'Matter, Mechanics (Statics, Kinetics, Dynamics, Fluid Dynamics), Thermodynamics, Optics, and '
                       'Wave Motion.',
        'duration': '40 Hours',
        'icon': 'Atom',
        'notes': [   {   'content': 'Conservation of energy in fluid flow: static pressure decreases as velocity '
                                    'increases.',
                         'order': 1,
                         'read_time': '15 min',
                         'title': 'Bernoulli Principle & Venturi Tube Dynamics'}],
        'price': '199',
        'status': 'Active',
        'subcategory': 'EASA PART 66 - MODULES',
        'title': 'Module 2: Physics'},
    {   'books': [   {   'file_name': 'EASA_MODULE_03.pdf',
                         'file_size': '21.0 MB',
                         'format': 'PDF (upload)',
                         'pages': 260,
                         'title': 'Module 3: Electrical Fundamentals Technical Handbook'}],
        'category': 'module',
        'code': 'PART66-M03',
        'description': 'Electron theory, static electricity, Ohm’s law, Kirchhoff’s laws, AC theory, transformers, '
                       'filters, and DC/AC generators.',
        'duration': '45 Hours',
        'icon': 'Zap',
        'notes': [   {   'content': 'Node current summation and loop voltage drops in dual-bus 28V DC architectures.',
                         'order': 1,
                         'read_time': '15 min',
                         'title': 'Kirchhoff Voltage and Current Laws in Aircraft Circuits'}],
        'price': '219',
        'status': 'Active',
        'subcategory': 'EASA PART 66 - MODULES',
        'title': 'Module 3: Electrical Fundamentals'},
    {   'books': [   {   'file_name': 'EASA_Part66_Module04_Electronics.pdf',
                         'file_size': '15.4 MB',
                         'format': 'PDF (upload)',
                         'pages': 180,
                         'title': 'EASA Part-66 Module 4: Semiconductor & Avionics Principles'}],
        'category': 'module',
        'code': 'PART66-M04',
        'description': 'Semiconductors, diodes, transistors, integrated circuits, printed circuit boards, and '
                       'servomechanisms.',
        'duration': '35 Hours',
        'icon': 'Cpu',
        'notes': [   {   'content': 'Reverse breakdown characteristics for stable reference voltages in avionics power '
                                    'supplies.',
                         'order': 1,
                         'read_time': '12 min',
                         'title': 'Zener Diode Voltage Regulation'}],
        'price': '199',
        'status': 'Active',
        'subcategory': 'EASA PART 66 - MODULES',
        'title': 'Module 4: Electronic Fundamentals'},
    {   'books': [   {   'file_name': 'EASA_Part66_Module05_Digital.pdf',
                         'file_size': '24.0 MB',
                         'format': 'PDF (upload)',
                         'pages': 290,
                         'title': 'Module 5: Digital Avionics & EFIS Cockpit Systems'}],
        'category': 'module',
        'code': 'PART66-M05',
        'description': 'Electronic Instrument Systems, Data Buses (ARINC 429, ARINC 629, MIL-STD-1553), Logic '
                       'Circuits, Fibre Optics, and Glass Cockpit EFIS.',
        'duration': '45 Hours',
        'icon': 'Monitor',
        'notes': [   {   'content': 'Labels, SDI, Data Field, SSM, and Parity bit.',
                         'order': 1,
                         'read_time': '15 min',
                         'title': 'ARINC 429 Bus Protocol 32-Bit Word Structure'}],
        'price': '229',
        'status': 'Active',
        'subcategory': 'EASA PART 66 - MODULES',
        'title': 'Module 5: Digital Techniques / Electronic Instrument Systems'},
    {   'books': [   {   'file_name': 'EASA_Part66_Module06_Materials.pdf',
                         'file_size': '18.2 MB',
                         'format': 'PDF (upload)',
                         'pages': 240,
                         'title': 'Module 6: Aviation Materials, Fasteners & Hardware'}],
        'category': 'module',
        'code': 'PART66-M06',
        'description': 'Aircraft materials (Ferrous, Non-ferrous, Composites), corrosion control, fasteners, pipes, '
                       'bearings, transmissions, and control cables.',
        'duration': '45 Hours',
        'icon': 'Layers',
        'notes': [   {   'content': 'Anodic vs cathodic index, protective primers, and sealants.',
                         'order': 1,
                         'read_time': '14 min',
                         'title': 'Galvanic Series and Dissimilar Metal Corrosion'}],
        'price': '219',
        'status': 'Active',
        'subcategory': 'EASA PART 66 - MODULES',
        'title': 'Module 6: Materials & Hardware'},
    {   'books': [   {   'file_name': 'EASA_Part66_Module07_Practices.pdf',
                         'file_size': '26.5 MB',
                         'format': 'PDF (upload)',
                         'pages': 320,
                         'title': 'Module 7: Aircraft Maintenance Practices & Workshop Standard'}],
        'category': 'module',
        'code': 'PART66-M07',
        'description': 'Safety precautions, workshop practices, tooling, engineering drawings, fits & clearances, '
                       'riveting, NDT, and aircraft disassembly.',
        'duration': '50 Hours',
        'icon': 'Hammer',
        'notes': [   {   'content': 'Effective torque calculation with in-line extensions.',
                         'order': 1,
                         'read_time': '15 min',
                         'title': 'Torque Wrenches: Breakaway Torque & Extension Formulas'}],
        'price': '239',
        'status': 'Active',
        'subcategory': 'EASA PART 66 - MODULES',
        'title': 'Module 7: Maintenance Practices'},
    {   'books': [   {   'file_name': 'EASA_Part66_Module08_Aerodynamics.pdf',
                         'file_size': '17.3 MB',
                         'format': 'PDF (upload)',
                         'pages': 200,
                         'title': 'Module 8: Subsonic and Transonic Aerodynamics Manual'}],
        'category': 'module',
        'code': 'PART66-M08',
        'description': 'Physics of the atmosphere, aerodynamics, airflow around wings, lift, drag, boundary layer, '
                       'high-lift devices, and flight stability.',
        'duration': '35 Hours',
        'icon': 'Compass',
        'notes': [   {   'content': 'Adverse pressure gradients and critical angle of attack.',
                         'order': 1,
                         'read_time': '15 min',
                         'title': 'Boundary Layer Separation & Stall Mechanics'}],
        'price': '199',
        'status': 'Active',
        'subcategory': 'EASA PART 66 - MODULES',
        'title': 'Module 8: Basic Aerodynamics'},
    {   'books': [   {   'file_name': 'EASA_Part66_Module09_HF.pdf',
                         'file_size': '15.9 MB',
                         'format': 'PDF (upload)',
                         'pages': 195,
                         'title': 'Module 9: Human Factors for Aircraft Maintenance Engineers'}],
        'category': 'module',
        'code': 'PART66-M09',
        'description': 'Human performance and limitations, social psychology, factors affecting performance, physical '
                       'environment, tasks, communication, and human error.',
        'duration': '35 Hours',
        'icon': 'UserCheck',
        'notes': [   {   'content': 'Latent organizational failures aligning with active errors.',
                         'order': 1,
                         'read_time': '15 min',
                         'title': 'James Reason Swiss Cheese Model of Accident Causation'}],
        'price': '199',
        'status': 'Active',
        'subcategory': 'EASA PART 66 - MODULES',
        'title': 'Module 9: Human Factors'},
    {   'books': [   {   'file_name': 'EASA_Part66_Module10_Legislation.pdf',
                         'file_size': '25.3 MB',
                         'format': 'PDF (upload)',
                         'pages': 300,
                         'title': 'Module 10: European Aviation Safety Legislation Comprehensive Guide'}],
        'category': 'module',
        'code': 'PART66-M10',
        'description': 'Regulatory framework, ICAO Chicago Convention, EASA Basic Regulation, Part-21, Part-66, '
                       'Part-145, Part-M, Part-CAMO, and Part-147.',
        'duration': '45 Hours',
        'icon': 'Shield',
        'notes': [   {   'content': 'Scope and certification authorizations for Category A, B1, B2, and C licences.',
                         'order': 1,
                         'read_time': '18 min',
                         'title': 'Part-66 Aircraft Maintenance Licence (AML) Privileges'}],
        'price': '249',
        'status': 'Active',
        'subcategory': 'EASA PART 66 - MODULES',
        'title': 'Module 10: Aviation Legislation'},
    {   'books': [   {   'file_name': 'EASA_Part66_Module11_Systems.pdf',
                         'file_size': '32.0 MB',
                         'format': 'PDF (upload)',
                         'pages': 380,
                         'title': 'Module 11: Turbine Aeroplane Structures & Systems Handbook'}],
        'category': 'module',
        'code': 'PART66-M11',
        'description': 'Airframe structures, flight controls, hydraulics, pneumatics, landing gear, air conditioning, '
                       'oxygen, and fuel systems for turbine aeroplanes.',
        'duration': '60 Hours',
        'icon': 'Plane',
        'notes': [   {   'content': 'Ailerons, elevators, rudder, spoilers, and triple hydraulic architecture.',
                         'order': 1,
                         'read_time': '20 min',
                         'title': 'Primary vs Secondary Flight Controls & Hydraulic Redundancy'}],
        'price': '269',
        'status': 'Active',
        'subcategory': 'EASA PART 66 - MODULES',
        'title': 'Module 11: Aeroplane Aerodynamics, Structures and Systems'},
    {   'books': [   {   'file_name': 'EASA_Part66_Module12_Helicopter.pdf',
                         'file_size': '28.5 MB',
                         'format': 'PDF (upload)',
                         'pages': 340,
                         'title': 'Module 12: Helicopter Aerodynamics & Flight Systems Manual'}],
        'category': 'module',
        'code': 'PART66-M12',
        'description': 'Rotary wing aerodynamics, swashplate mechanics, rotor heads, transmissions, tail rotor '
                       'anti-torque systems, and helicopter airframes.',
        'duration': '55 Hours',
        'icon': 'Compass',
        'notes': [   {   'content': 'Translational lift, dissymmetry of lift, and tail rotor drift compensation.',
                         'order': 1,
                         'read_time': '18 min',
                         'title': 'Swashplate Cyclic and Collective Pitch Control'}],
        'price': '259',
        'status': 'Active',
        'subcategory': 'EASA PART 66 - MODULES',
        'title': 'Module 12: Helicopter Aerodynamics, Structures and Systems'},
    {   'books': [   {   'file_name': 'EASA_Part66_Module13_Avionics.pdf',
                         'file_size': '34.0 MB',
                         'format': 'PDF (upload)',
                         'pages': 410,
                         'title': 'Module 13: Aircraft Avionics & Flight Guidance Systems'}],
        'category': 'module',
        'code': 'PART66-M13',
        'description': 'Avionics syllabus for Category B2 AML candidates: Communications (VHF/HF/SATCOM), Navigation '
                       '(VOR/ILS/GNSS/DME/TCAS), Auto-flight, Radar, and Instruments.',
        'duration': '60 Hours',
        'icon': 'Radio',
        'notes': [   {   'content': '90 Hz and 150 Hz depth of modulation for runway centerline and descent path '
                                    'tracking.',
                         'order': 1,
                         'read_time': '18 min',
                         'title': 'ILS Localizer & Glideslope Carrier Frequencies'}],
        'price': '279',
        'status': 'Active',
        'subcategory': 'EASA PART 66 - MODULES',
        'title': 'Module 13: Aircraft Aerodynamics, Structures and Systems (Avionic)'},
    {   'books': [   {   'file_name': 'EASA_Part66_Module14_Propulsion.pdf',
                         'file_size': '22.0 MB',
                         'format': 'PDF (upload)',
                         'pages': 270,
                         'title': 'Module 14: Avionic Propulsion & FADEC Controls Manual'}],
        'category': 'module',
        'code': 'PART66-M14',
        'description': 'Avionic propulsion engine systems, Electronic Engine Control (FADEC), engine indication, '
                       'ignition systems, and thrust reverser electrical interlocks.',
        'duration': '45 Hours',
        'icon': 'Cpu',
        'notes': [   {   'content': 'Permanent Magnet Alternators guaranteeing self-sufficient electrical power above '
                                    '10% engine core speed.',
                         'order': 1,
                         'read_time': '15 min',
                         'title': 'FADEC Dual-Channel Power Supplies (Dedicated PMA)'}],
        'price': '249',
        'status': 'Active',
        'subcategory': 'EASA PART 66 - MODULES',
        'title': 'Module 14: Propulsion'},
    {   'books': [   {   'file_name': 'EASA_Part66_Module15_GasTurbines.pdf',
                         'file_size': '29.0 MB',
                         'format': 'PDF (upload)',
                         'pages': 350,
                         'title': 'Module 15: Gas Turbine Engine Mechanical Systems Handbook'}],
        'category': 'module',
        'code': 'PART66-M15',
        'description': 'Gas turbine fundamentals, compressor stalls, combustor chambers, axial vs radial turbines, '
                       'exhaust systems, and thrust reversers.',
        'duration': '55 Hours',
        'icon': 'Flame',
        'notes': [   {   'content': 'Aerodynamic breakdown of compressor blades and automated mitigation using '
                                    'variable vanes.',
                         'order': 1,
                         'read_time': '16 min',
                         'title': 'Compressor Surge, Stalls & Bleed Valve Operation'}],
        'price': '259',
        'status': 'Active',
        'subcategory': 'EASA PART 66 - MODULES',
        'title': 'Module 15: Gas Turbines'},
    {   'books': [   {   'file_name': 'EASA_Part66_Module16_PistonEngines.pdf',
                         'file_size': '21.5 MB',
                         'format': 'PDF (upload)',
                         'pages': 260,
                         'title': 'Module 16: Aviation Piston Engines & Fuel Metering Systems'}],
        'category': 'module',
        'code': 'PART66-M16',
        'description': 'Four-stroke and two-stroke reciprocating engines, carburation, fuel injection, magneto '
                       'dual-ignition systems, and turbocharging.',
        'duration': '45 Hours',
        'icon': 'Wrench',
        'notes': [   {   'content': 'Self-contained impulse coupling magnetos, breaker points, and spark plug timing.',
                         'order': 1,
                         'read_time': '15 min',
                         'title': 'Aircraft Magneto Ignition & P-lead Grounding'}],
        'price': '229',
        'status': 'Active',
        'subcategory': 'EASA PART 66 - MODULES',
        'title': 'Module 16: Piston Engines'},
    {   'books': [   {   'file_name': 'EASA_Part66_Module17_Propellers.pdf',
                         'file_size': '19.8 MB',
                         'format': 'PDF (upload)',
                         'pages': 230,
                         'title': 'Module 17: Aircraft Propellers & Governor Control Manual'}],
        'category': 'module',
        'code': 'PART66-M17',
        'description': 'Propeller blade theory, constant-speed governors, feathering, reverse pitch, synchronization, '
                       'de-icing boots, and blade dynamic balancing.',
        'duration': '40 Hours',
        'icon': 'RotateCw',
        'notes': [   {   'content': 'Underspeed, on-speed, and overspeed states modulating oil pressure to blade pitch '
                                    'pistons.',
                         'order': 1,
                         'read_time': '15 min',
                         'title': 'Constant Speed Propeller Governors: Flyweights & Speeder Spring'}],
        'price': '229',
        'status': 'Active',
        'subcategory': 'EASA PART 66 - MODULES',
        'title': 'Module 17: Propellers'},
    {   'books': [   {   'file_name': 'EASA_Part66_Module18_ElectricPowerplant.pdf',
                         'file_size': '24.0 MB',
                         'format': 'PDF (upload)',
                         'pages': 280,
                         'title': 'Module 18: Electric & Hybrid Aircraft Propulsion Systems'}],
        'category': 'module',
        'code': 'PART66-M18',
        'description': 'Electric and hybrid aircraft propulsion systems, high-voltage battery architectures, '
                       'inverters, brushless DC motors, thermal management, and HV safety procedures.',
        'duration': '45 Hours',
        'icon': 'BatteryCharging',
        'notes': [   {   'content': 'Pre-charge contactors, battery management systems (BMS), and emergency manual '
                                    'service disconnects.',
                         'order': 1,
                         'read_time': '16 min',
                         'title': 'High Voltage Interlock Loops (HVIL) & Isolation Monitoring'}],
        'price': '259',
        'status': 'Active',
        'subcategory': 'EASA PART 66 - MODULES',
        'title': 'Module 18: Electric Powerplant'}]

class Command(BaseCommand):
    help = (
        "Seed curriculum database with 24 subjects (6 courses, 18 modules), "
        "25 textbooks, and 25 notes without recertification data."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--clear",
            action="store_true",
            help="Clear existing curriculum subjects, books, and notes before seeding.",
        )

    def handle(self, *args, **options):
        clear = options.get("clear", False)

        with transaction.atomic():
            if clear:
                Note.objects.all().delete()
                Book.objects.all().delete()
                Subject.objects.all().delete()
                self.stdout.write(self.style.WARNING("Cleared existing curriculum records."))

            subjects_created = 0
            subjects_updated = 0
            books_created = 0
            books_updated = 0
            notes_created = 0
            notes_updated = 0

            for item in CURRICULUM_SEED_DATA:
                subject_defaults = {
                    "title": item["title"],
                    "category": item["category"],
                    "subcategory": item.get("subcategory", ""),
                    "description": item.get("description", ""),
                    "price": Decimal(str(item.get("price", "0.00"))),
                    "duration": item.get("duration", ""),
                    "status": item.get("status", SubjectStatus.ACTIVE),
                    "icon": item.get("icon", "BookOpen"),
                }

                subject, s_created = Subject.objects.update_or_create(
                    code=item["code"],
                    defaults=subject_defaults,
                )
                if s_created:
                    subjects_created += 1
                else:
                    subjects_updated += 1

                for book_data in item.get("books", []):
                    b_title = book_data["title"]
                    file_name = book_data.get("file_name", "handbook.pdf")

                    existing_book = Book.objects.filter(subject=subject, title=b_title).first()
                    book_file = existing_book.file if (existing_book and existing_book.file) else ContentFile(
                        b"%PDF-1.4 simulated pdf technical handbook content\n",
                        name=file_name,
                    )

                    book_defaults = {
                        "format": book_data.get("format", "PDF (upload)"),
                        "file": book_file,
                        "file_name": file_name,
                        "file_size": book_data.get("file_size", ""),
                        "pages": book_data.get("pages", 0),
                    }

                    _, b_created = Book.objects.update_or_create(
                        subject=subject,
                        title=b_title,
                        defaults=book_defaults,
                    )
                    if b_created:
                        books_created += 1
                    else:
                        books_updated += 1

                for note_data in item.get("notes", []):
                    n_title = note_data["title"]
                    note_defaults = {
                        "read_time": note_data.get("read_time", "15 min"),
                        "content": note_data.get("content", ""),
                        "order": note_data.get("order", 1),
                    }

                    _, n_created = Note.objects.update_or_create(
                        subject=subject,
                        title=n_title,
                        defaults=note_defaults,
                    )
                    if n_created:
                        notes_created += 1
                    else:
                        notes_updated += 1

            self.stdout.write(
                self.style.SUCCESS(
                    "Successfully seeded curriculum: 24 subjects (6 courses, 18 modules), 25 books, and 25 notes."
                )
            )
