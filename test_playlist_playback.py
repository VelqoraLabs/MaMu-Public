import unittest, random
from types import SimpleNamespace
from violet import Player
class Var:
    def __init__(self,v):self.v=v
    def get(self):return self.v
    def set(self,v):self.v=v
class PlaybackTests(unittest.TestCase):
    def player(self):
        p=Player.__new__(Player)
        p.data={'favorites':[],'history':{},'hidden_rows':{'list:A':['hidden']}}
        p.tracks={k:{'path':k,'title':k,'artist':'','album':''} for k in ('a','b','c','d','e','missing','hidden')}
        p.lists={'A':['a','missing','b','hidden','c'],'B':['d','a','e'],'Empty':['missing']}
        p.view='list:A';p.play_context=None;p.lang='en';p.search=Var('b')
        p.shuffle=Var(False);p.repeat=Var('off');p.playqueue=[];p.qpos=-1;p.order=[];p.cursor=0;p.current=None;p.status=Var('');p.playing=False
        p.exists=lambda t:t['path']!='missing'
        p.paint_modes=lambda:None;p.save=lambda:None;p.checkpoint=lambda:None;p.leave_listener=lambda *args:False
        p.loaded=[]
        def load(i,*a):p.current=i;p.loaded.append(i);p.playing=True
        p.load=load;p.stop=lambda:setattr(p,'playing',False)
        p.selected=lambda:['b']
        return p
    def test_selected_whole_list(self):
        p=self.player();p.play_selected()
        self.assertEqual(p.playqueue,['a','b','c']);self.assertEqual(p.current,'b')
        p.view='list:B';p.advance(1);self.assertEqual(p.current,'c')
        p.advance(1,auto=True);self.assertFalse(p.playing)
        p.advance(-1);self.assertEqual(p.current,'b')
    def test_shuffle_each_once(self):
        p=self.player();p.start_collection(True)
        p.advance(1,auto=True);p.advance(1,auto=True);p.advance(1,auto=True)
        self.assertCountEqual(p.loaded,['a','b','c']);self.assertFalse(p.playing)
    def test_shuffle_new_collection(self):
        p=self.player();p.start_collection(False);p.view='list:B';p.flip_shuffle()
        self.assertTrue(p.shuffle.get());self.assertEqual(p.playqueue,['d','a','e']);self.assertEqual(p.play_context,'list:B')
    def test_repeat_one_and_all(self):
        p=self.player();p.start_collection(False);p.repeat.set('one');p.advance(1,auto=True)
        self.assertEqual(p.current,'a');p.repeat.set('all')
        for _ in range(3):p.advance(1,auto=True)
        self.assertEqual(p.current,'a')
    def test_repeat_shuffle_no_immediate_duplicate(self):
        for seed in range(25):
            random.seed(seed);p=self.player();p.start_collection(True);p.repeat.set('all')
            p.advance(1,auto=True);p.advance(1,auto=True);p.advance(1,auto=True)
            self.assertNotEqual(p.loaded[-1],p.loaded[-2])
            self.assertCountEqual(p.loaded[:3],['a','b','c'])
    def test_empty_collection_preserves_playback(self):
        p=self.player();p.start_collection(False);p.view='list:Empty'
        self.assertFalse(p.start_collection(True));self.assertEqual(p.playqueue,['a','b','c'])
    def test_previous_shuffle_history(self):
        p=self.player();p.start_collection(True);first=p.current;p.advance(1);second=p.current
        p.advance(-1);self.assertEqual(p.current,first);p.advance(1);self.assertEqual(p.current,second)
if __name__=='__main__':unittest.main()
