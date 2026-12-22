
# Routing + validation: delegates to the unmodified v1.4 / fast-v3.1 conversion engines.
import io,os,csv,json,traceback,zipfile,collections
from pathlib import Path
VERSION = "2.12"

def kind_from_source(blob,name):
    if name.lower().endswith('.csv'):
        parse_csv_rows(blob)
        return 'sequence_download'
    if not name.lower().endswith('.xlsx'):
        raise ValueError('Only .xlsx and paired-row .csv are supported')
    wb=openpyxl.load_workbook(io.BytesIO(blob),read_only=True,data_only=True)
    try:
        if intake_identify(wb):return 'sequence_intake'
        if 'Sequence' in wb.sheetnames and wb['Sequence'].cell(2,3).value=='IgG Name':return 'v31'
        _,kind=find_input(wb)
        return {'v42':'v42','ec':'ec','legacy':'sequence_download'}[kind]
    finally: wb.close()

def chain_label(base,chains,split):
    """Suffix an output label only when the input holds a mix of one- and two-chain designs."""
    return base if not split else f'{base}_{chains}chain'


def output_family(label):
    for family in ('v3.1','v4.2','EC_upload'):
        if label==family or label.startswith(family+'_'):return family
    return label


def split_v42_source(blob, keep_rows):
    """The source v4.2 workbook holding only keep_rows, in source order."""
    return rebuild_v42_source(blob, sorted(r for r in keep_rows if r >= 4))


def rebuild_v42_source(blob, ordered_rows):
    """Return the source v4.2 workbook holding ordered_rows (source row numbers) in that order,
    compacted from row 4 and keeping every other sheet, the Antibody Settings, the add-on
    selections, the cell styles and the template's own formula scaffold."""
    from copy import copy as copy_style
    from openpyxl.formula.translate import Translator
    workbook=openpyxl.load_workbook(io.BytesIO(blob))
    try:
        sheet=workbook['Antibody Designs']
        keep=[r for r in ordered_rows if r>=4]
        last=sheet.max_row
        snapshot={r:[(sheet.cell(r,c).value,sheet.cell(r,c)._style) for c in range(1,38)] for r in keep}
        for index,source_row in enumerate(keep):
            target=index+4
            for column,(value,style) in enumerate(snapshot[source_row],1):
                cell=sheet.cell(target,column)
                if isinstance(value,str) and value.startswith('=') and target!=source_row:
                    origin=f'{get_column_letter(column)}{source_row}'
                    value=Translator(value,origin=origin).translate_formula(f'{get_column_letter(column)}{target}')
                cell.value=value
                cell._style=copy_style(style)
        # Clear the rows the split leaves behind; the template's own formula scaffold stays put.
        for row in range(len(keep)+4,last+1):
            for column in range(1,38):
                cell=sheet.cell(row,column)
                if cell.data_type!='f':cell.value=None
        buffer=io.BytesIO();workbook.save(buffer)
        return buffer.getvalue()
    finally:workbook.close()


def make_v3_from_v42(v42_bytes):
    out,count,issues=convert_v3(v42_bytes)
    return out, count, [f"v3.1 {issue['location']}: {issue['status']} | original={issue['original']!r}; selected={issue['selected']!r}" for issue in issues]


def validate_workbook(blob, expected_rows, kind):
    kind=output_family(kind)
    wb=openpyxl.load_workbook(io.BytesIO(blob),read_only=True,data_only=True)
    try:
        if kind=='v3.1':
            ws=wb['Sequence']; assert ws.cell(2,3).value=='IgG Name'
            cnt=sum(1 for row in ws.iter_rows(min_row=4,min_col=3,max_col=3,values_only=True) if row[0])
        elif kind=='v4.2':
            ws=wb['Antibody Designs']
            cnt=sum(1 for row in ws.iter_rows(min_row=4,min_col=3,max_col=3,values_only=True) if row[0])
        else:
            ws=wb['Data entry']
            hdr={norm(c.value):c.column for c in ws[3] if c.value}
            assert 'iggname' in hdr
            cnt=sum(1 for row in ws.iter_rows(min_row=4,min_col=hdr['iggname'],max_col=hdr['iggname'],values_only=True) if row[0])
        if cnt!=expected_rows:raise AssertionError(f'Expected {expected_rows} entries, found {cnt} in {kind}')
        return cnt
    finally:wb.close()

def sequence_rows(blob,name):
    if name.lower().endswith('.csv'):
        return parse_csv_rows(blob)[0]
    wb=openpyxl.load_workbook(io.BytesIO(blob),data_only=True)
    try:return parse(wb)[0]
    finally:wb.close()

def process_one(blob,name):
    kind=kind_from_source(blob,name)
    output=[]
    if kind=='v31':
        v3,count,issues=make_v3_from_v42(blob)
        output.append(('v3.1',v3,count,issues,'Existing v3.1 input normalized onto supplied template'))
    elif kind in ('v42','sequence_intake'):
        if kind=='sequence_intake':intake_validate(blob)
        rows=sequence_rows(blob,name)
        lengths=sorted(set(len(record['chains']) for record in rows))
        split=len(lengths)>1
        for chains in lengths:
            selected=[record for record in rows if len(record['chains'])==chains]
            ec,ec_notes,ec_meta=convert_bytes(blob,name,EC_TEMPLATES,chains_filter=chains if split else None)
            messages=ec_meta.get('warnings',[])
            if kind=='sequence_intake':
                def source_address(match):
                    return f'Sequence!{match.group(1)}{int(match.group(2))-2}'
                import re
                ec_notes=re.sub(r'Antibody Designs!([A-Z]+)([0-9]+)',source_address,ec_notes).replace('Worksheet: Antibody Designs','Worksheet: Sequence')
                messages=[re.sub(r'Antibody Designs!([A-Z]+)([0-9]+)',source_address,message) for message in messages]
                ec_notes='Input format: row-1 Sequence intake (input only; EC_upload output)\n'+ec_notes
            output.append((chain_label('EC_upload',chains,split),ec,len(selected),messages,ec_notes))
            # The row-1 Sequence intake is an input-only format: EC_upload only, no v3.1/v4.2.
            if kind!='v42':continue
            part=blob if not split else split_v42_source(blob,{record['row'] for record in selected})
            if split:
                # A mixed workbook also comes back as v4.2, same format, one file per chain count.
                output.append((chain_label('v4.2',chains,split),part,len(selected),
                               [],f'Input: {name}\nOutput: v4.2 ({chains}-chain subset of a mixed one/two-chain workbook)\nAntibodies: {len(selected)}\nSource rows: '+', '.join(str(record['row']) for record in selected)))
            v3,count,issues=make_v3_from_v42(part)
            output.append((chain_label('v3.1',chains,split),v3,count,issues,
                           '' if not split else f'v3.1 for the {chains}-chain subset of a mixed one/two-chain workbook'))
    elif kind=='ec':
        rows=sequence_rows(blob,name)
        lengths=sorted(set(len(record['chains']) for record in rows))
        split=len(lengths)>1
        for chains in lengths:
            selected=[record for record in rows if len(record['chains'])==chains]
            v42,notes,meta=convert_to_v42(selected,name,V42_TEMPLATE)
            output.append((chain_label('v4.2',chains,split),v42,len(selected),meta.get('warnings',[]),notes))
    else:
        rows=sequence_rows(blob,name)
        lengths=sorted(set(len(record['chains']) for record in rows))
        split=len(lengths)>1
        for chains in lengths:
            selected=[record for record in rows if len(record['chains'])==chains]
            ec,ec_notes,ec_meta=convert_bytes(blob,name,EC_TEMPLATES,chains_filter=chains if split else None)
            output.append((chain_label('EC_upload',chains,split),ec,len(selected),ec_meta.get('warnings',[]),ec_notes))
            v42,v42_notes,v42_meta=convert_to_v42(selected,name,V42_TEMPLATE)
            output.append((chain_label('v4.2',chains,split),v42,len(selected),v42_meta.get('warnings',[]),v42_notes))
            v3,count,issues=make_v3_from_v42(v42)
            output.append((chain_label('v3.1',chains,split),v3,count,issues,'Sequence Download via v4.2'))
    for label,content,n,warnings,notes in output:
        validate_workbook(content,n,label)
    return kind,output

def run_unified(uploaded, output_dir='converted'):
    output_dir=Path(output_dir);output_dir.mkdir(parents=True,exist_ok=True)
    archives=[]
    for name,blob in uploaded.items():
        stem=Path(name.replace('\\','/')).stem
        base=f'{stem}_converted_v{VERSION}'
        report=[];warnings=[];generated=[]
        def report_row(label,count,status,detail=''):
            report.append([name,label,count,status,detail,VERSION])
        try:
            inspection=inspect_v42(blob) if name.lower().endswith('.xlsx') else {'extra_rows':[]}
            if inspection['extra_rows']:
                # More than two constructs: reject the normal routes and emit only the genes
                # template (or the codon-optimization input when an insert is amino-acid).
                reason='3–4 construct fields found on source rows '+', '.join(map(str,inspection['extra_rows']))
                report_row('v3.1',0,'REJECTED',reason)
                report_row('EC_upload',0,'REJECTED',reason)
                # The workbook itself comes back rearranged: four-construct designs first, then
                # three, two and one. The genes / codon outputs follow the same arrangement.
                order=construct_order(inspection)
                if order:
                    grouped=rebuild_v42_source(blob,order)
                    generated.append((f'{base}_v4.2_grouped.xlsx',grouped))
                    counts=collections.Counter(len(record['constructs']) for record in inspection['rows'])
                    report_row('v4.2_grouped',len(order),'OK','Source workbook rearranged by construct count ('+
                               ', '.join(f'{counts[n]}x {n}-construct' for n in sorted(counts,reverse=True) if counts[n])+')')
                files,genes_report,audit=convert_extra(blob,inspection,base,VERSION,source=name)
                for filename,content in files:generated.append((filename,content))
                for label,count,status,detail in genes_report:report_row(label,count,status,detail)
            else:
                kind,outputs=process_one(blob,name)
                for label,content,count,issues,notes in outputs:
                    generated.append((f'{base}_{label}.xlsx',content))
                    report_row(label,count,'OK',f'{len(issues)} review items')
                    warnings.extend([[name,label,issue] for issue in issues])
                    if notes:generated.append((f'{base}_{label}_notes.txt',notes.encode('utf-8')))
                # Additional output for any format: codon-optimization input for amino-acid
                # constructs (same AA logic as the genes route). The standard conversion above is
                # unchanged; this only adds a CSV when amino-acid inserts are present. Scan the
                # v4.2 representation of the input (the source for v4.2/sequence intake, or the
                # generated v4.2 for EC/sequence-download inputs).
                v42_sources=[]
                if name.lower().endswith('.xlsx'):v42_sources.append(blob)
                v42_sources.extend(content for label,content,count,issues,notes in outputs if output_family(label)=='v4.2')
                cellline=''
                for src in v42_sources:
                    cellline=cellline or read_cellline(src)
                codon=[]
                for src in v42_sources:
                    try:rows,_=codon_rows_for(inspect_v42(src),cellline)
                    except Exception:rows=[]
                    if rows:codon=rows;break
                if codon:
                    generated.append((f'{base}_codon_opt_input.csv',codon_csv(codon)))
                    report_row('codon_opt_input',len(codon),'ACTION','Amino-acid constructs detected; codon-optimization input provided in addition to the standard conversion')
        except Exception as exc:
            report_row('conversion',0,'FAILED',str(exc))
        def csvdata(header,rows):
            out=io.StringIO();writer=csv.writer(out);writer.writerow(header);writer.writerows(rows)
            return out.getvalue().encode('utf-8-sig')
        path=output_dir/f'{base}.zip'
        with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as archive:
            for filename,content in generated:archive.writestr(filename,content)
            archive.writestr(f'{base}_report.csv',csvdata(['Input','Output','Rows','Status','Detail','Converter version'],report))
            archive.writestr(f'{base}_warnings.csv',csvdata(['Input','Output','Warning'],warnings))
        with zipfile.ZipFile(path) as archive:
            if archive.testzip() is not None:raise ValueError('Output ZIP integrity check failed')
        archives.append(path)
    return archives
