"""Map selected v4.2 services to v3.1; preserve uncertain requests in notes."""
import re
import openpyxl

NS='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
def norm(v):return re.sub(r'[^a-z0-9]','',str(v or '').lower())
def occupied(v):
    return v is not None and str(v).strip() and not any(x in str(v).upper() for x in ('PLEASE SELECT','CHOOSE FROM DROPDOWN'))


def service_row(label):
    s=norm(label)
    if 'endotoxin' in s:return 3
    if 'analyticalsec' in s or s=='asec':return 4
    if 'nanodsf' in s or 'prometheuspanta' in s:return 5
    if 'bvpelisa' in s:return 6
    if 'acsins' in s or 'affinitycaptureselfinteraction' in s:return 7
    if 'crossinteractionchromatography' in s or s=='cic':return 8
    if 'ovaofftarget' in s:return 9
    if 'hydrophobicinteractionchromatography' in s or s=='hic':return 10
    if 'hydrophobicinteraction' in s:return 11
    if 'epitopebinning' in s:return 13 if 'spr' in s else None
    if 'spr' in s and ('affinity' in s or 'kinetics' in s):return 12
    if ('bli' in s or 'octet' in s):
        if 'ligandblocking' in s:return 15
        if 'multipoint' in s or 'affinitydetermination' in s:return 16
        if 'affinityranking' in s or 'singlepointkinetics' in s:return 14
    if 'massspectrometry' in s and 'intactmass' in s:return 17
    return None


def is_service(label):return service_row(label) is not None


def map_addons(source,template_path,services,details,set_cell,report):
    template=openpyxl.load_workbook(template_path,data_only=True)
    sheet=template['Additional Service Requests']
    def text(root,address):
        cell=root.find(f".//{NS}c[@r='{address}']")
        return ''.join(cell.itertext()) if cell is not None else ''
    def note(root,address,value):
        if not occupied(value):return
        old=text(root,address)
        if str(value) not in old.split('\n'):set_cell(root,address,old+'\n'+str(value) if old else str(value))
    def fallback(label,value,extra,location):
        content=f'{location} | {label}: {value if occupied(value) else ""}'
        if occupied(extra):content+=' | '+str(extra)
        note(details,'C17',content)
        report(location,value,'Order Details!C17','unmapped add-on preserved in notes; review')
    def options(row):
        return [str(v) for dv in sheet.data_validations.dataValidation if dv.type=='list' and f'B{row}' in dv.sqref
                for v in (dv.formula1 or '').strip('"').split(',')]
    def choice(row,value):
        choices=options(row)
        matched=[v for v in choices if norm(v)==norm(value)]
        return matched[0] if len(matched)==1 else None
    states={}
    def service(label,value,extra,location):
        if not occupied(value) and not occupied(extra):return
        row=service_row(label)
        if row is None:
            fallback(label,value,extra,location);return
        address=f'C{row}';s=norm(label)
        # nanoDSF alone cannot authorize the bundled DLS assay.
        partial=row==5 and 'dls' not in s and 'dynamiclightscattering' not in s and 'prometheuspanta' not in s
        selected=choice(row,value)
        positive=bool(re.match(r'^yes(?:\b|\s*\()',str(value or '').strip(),re.I))
        negative=norm(value) in ('no','false','notrequested','na','none')
        if positive and not partial:selected=choice(row,'Yes')
        if selected is not None and not partial:
            states.setdefault(row,set()).add(True)
            set_cell(services,f'B{row}',selected)
            report(location,value,f'Additional Service Requests!B{row} = {selected}','mapped add-on to exact template dropdown option')
            # Retain method/scope qualifiers, not just the affirmative value.
            if norm(label)!=norm(sheet.cell(row,1).value) or norm(value)!='yes':note(services,address,f'{label}: {value}')
        elif negative:
            states.setdefault(row,set()).add(False)
            note(services,address,f'{label}: {value}')
        elif occupied(value):
            note(services,address,f'{label}: {value}')
            report(location,value,f'Additional Service Requests!{address}','scope/option uncertain; original request preserved in notes; review')
        if occupied(extra):note(services,address,f'{label}: {extra}')
    try:
        if 'Antibody Settings' in source.sheetnames:
            for row_number,row in enumerate(source['Antibody Settings'].iter_rows(max_col=3,values_only=True),1):
                if is_service(row[0]):service(row[0],row[1],row[2],f'Antibody Settings!B{row_number}')
        if 'Characterization Add-ons' not in source.sheetnames:return
        active='services';antigen=None
        antigen_fields={'targetantigenname':0,'targetantigentagsifapplicable':1,'targetantigensupplier':2,
                        'suppliedtargetantigenstorageconditions':3,'suppliedtargetantigendetailsformulationstoragebuffer':4,
                        'molecularweight':7,'molecularweightkda':7}
        for row_number,row in enumerate(source['Characterization Add-ons'].iter_rows(max_col=4,values_only=True),1):
            group,label,value,extra=row
            g=norm(group);key=norm(label)
            if g.startswith('custompositivecontrol') or g.startswith('custompostivecontrol') or g=='positivecontrol':active='control'
            if g=='antigens' or (isinstance(group,str) and group.startswith('Antigens listed')):active='antigens'
            m=re.fullmatch(r'customantigen(\d+)',key)
            if m:active='custom';antigen=int(m[1]);continue
            if row_number<=2:continue
            if active=='services':service(label or group,value,extra,f'Characterization Add-ons!C{row_number}');continue
            if not occupied(value) and not occupied(extra):continue
            if active=='control':
                if norm(value)=='controlantibodyname':continue
                fallback('Positive control'+(f' {label}' if occupied(label) else ''),value,extra,f'Characterization Add-ons!C{row_number}');continue
            if active=='antigens':
                m=re.fullmatch(r'antigen(\d+)',key)
                if not m:
                    fallback(label or group,value,extra,f'Characterization Add-ons!C{row_number}');continue
                index=int(m[1]);offset=0
            else:
                index=antigen
                offset=antigen_fields.get(key)
                if key.startswith('vendorsuppliedtargetantigen'):offset=5
                if key.startswith('targetantigenrequests'):offset=6
                if key.startswith('oligomericcondition'):offset=8
            if index is None or index>3 or offset is None:
                fallback(f'Antigen {index}: {label}',value,extra,f'Characterization Add-ons!C{row_number}');continue
            target=19+9*(index-1)+offset
            # Antigen-name rows are merged A:C section headings, not input cells.
            if offset==0:
                if occupied(value):note(services,f'C{target+1}',f'Target Antigen {index}: {value}')
                if occupied(extra):note(services,f'C{target+1}',extra)
                report(f'Characterization Add-ons!C{row_number}',value,f'Additional Service Requests!C{target+1}','antigen identity preserved in notes beside its section; merged heading retained')
                continue
            # Unresolved stock-menu instructions are notes, never an antigen name.
            if occupied(value) and not re.search(r'not found|fill out custom',str(value),re.I):
                selected=choice(target,value) if options(target) else value
                existing=text(services,f'B{target}')
                if selected is None or (existing and norm(existing)!=norm(selected)):
                    note(services,f'C{target}',f'{label}: {value}')
                    report(f'Characterization Add-ons!C{row_number}',value,f'Additional Service Requests!C{target}','antigen option/conflict preserved in notes; review')
                else:set_cell(services,f'B{target}',selected)
            elif occupied(value):note(services,f'C{target}',f'{label}: {value}')
            if occupied(extra):note(services,f'C{target}',extra)
    finally:
        for row,values in states.items():
            if len(values)>1:
                set_cell(services,f'B{row}',None)
                note(services,f'C{row}','Conflicting source selections: review before requesting this service.')
                report(f'Additional Service Requests!B{row}',None,None,'conflicting selections left blank; originals preserved in notes')
        template.close()
