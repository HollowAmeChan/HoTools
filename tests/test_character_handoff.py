"""Pure receipt and edit-plan tests. No need to start Blender."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'.agents/skills/ho-character-handoff/scripts'))
from handoff_contract import check_plan, check_mapping, read, receipt, write


class CharacterHandoff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dir = self.root/'HoFBX'
        self.dir.mkdir()
        self.plan=dict(version=1,sourceSha256='1'*64,armature='Main',meshes=['Head','Jacket'])
        slots = ['Hips','Spine','Head']+[s+b for s in ('Left','Right')
                 for b in ('UpperArm','LowerArm','Hand','UpperLeg','LowerLeg','Foot')]
        marks = [dict(bone='b'+s,humanName=s) for s in slots]
        self.rig=dict(name='Main',marks=marks,collections=[dict(name='Root',parent='',bones=['bHips'])],
                      bones=[m['bone'] for m in marks],correctiveDrivers=[
                          dict(mesh='Jacket',key='Cuff',enabled=True),dict(mesh='Jacket',key='A',enabled=True)])
        self.meshes={'Head':dict(keys={'Open':{}}),'Jacket':dict(keys={'A':{},'Cuff':{}})}
        self.face=dict(meshes=['Head'],keys=['Open'])
        (self.root/'Character.fbx').write_bytes(b'test')
        def put(suffix,d):
            write(self.dir/('Character_'+suffix+'.json'),d)
        put("humanoid",dict(version='2.0',armatures=[dict(armatureName='Main',bones=[
            dict(humanName=m['humanName'],boneName=m['bone']) for m in marks])]))
        put("constraint",dict(schemaVersion=4,exportOptions=dict(appliedConstraints=False),
                              diagnostics=[],sources=[],declarations=[],registry={}))
        put("collection",dict(version='1.0',collections=self.rig['collections']))
        put("bs_corrective",dict(version=5,rules=[dict(tasks=[dict(targets=[dict(mesh='Jacket',shapeKey='A')])])]))
        put("unity",dict(version='3.0',fbxFile='Character.fbx',
                         files=[dict(file=p.name) for p in self.dir.glob('*.json') if 'humanoid' not in p.name]))

    def test_missing_index_line_and_unlisted_driver_are_distinct(self):
        result=receipt(self.root,self.rig,self.meshes,self.face)
        self.assertEqual(result['omittedByIndex'],['Character_humanoid.json'])
        self.assertTrue(result['requiresReview'])
        self.assertFalse(result['constraintReview'])
        self.assertEqual([d['key'] for d in result['unlistedCorrectives']],['Cuff'])
        self.assertEqual(len(result['files']),6)

    def test_scope_and_ownership(self):
        for face in (dict(meshes=['Jacket'],keys=['A']),dict(meshes=['Jacket'],keys=['Cuff']),
                     dict(meshes=['Head'],keys=['Unknown'])):
            with self.subTest(face=face), self.assertRaises(ValueError):
                receipt(self.root,self.rig,self.meshes,face)
        with self.assertRaises(ValueError):
            receipt(self.root,self.rig,{'Head':self.meshes['Head']},self.face)

    def test_collection_and_missing_sidecar(self):
        self.rig['collections'][0]['bones']=[]
        with self.assertRaises(ValueError):
            receipt(self.root,self.rig,self.meshes,self.face)
        (self.dir/'Character_humanoid.json').unlink()
        with self.assertRaises(ValueError):
            receipt(self.root,self.rig,self.meshes,self.face)

    def test_unsupported_changes(self):
        check_plan(self.plan)
        gain=dict(mesh='Head',keys=['Open'],scale=.9)
        check_plan(dict(self.plan,gains=[gain]))
        for addition in (dict(command='x'),dict(gains=[gain,gain]),dict(gains=[dict(gain,scale=float('nan'))]),
                         dict(meshes=['Head','Head']),dict(marks=[dict(bone='a',to='b')]),
                         dict(copies=[dict(mesh='Head',keys=['Open'])]),
                         dict(exportOnlyOmit=[dict(controlRig='Main',type='COPY_LOCATION',name='bad',count=1)]),
                         dict(correctiveScope=[dict(mesh='other',ruleId='foo',count=1)])):
            with self.subTest(change=addition), self.assertRaises(ValueError):
                check_plan(dict(self.plan,**addition))

    def test_marks(self):
        with self.assertRaises(ValueError):
            check_mapping(self.rig['marks']+[self.rig['marks'][0]])
        with self.assertRaises(ValueError):
            check_mapping(self.rig['marks'][1:])

    def test_duplicate_and_exclusive(self):
        p=self.root/'test.json'
        p.write_text('{"x":1,"x":2}',encoding='utf8')
        with self.assertRaises(ValueError):
            read(p)
        with self.assertRaises(FileExistsError):
            write(p,{})
        self.assertEqual(json.loads(p.read_text())['x'],2)


if __name__=='__main__':
    unittest.main()
