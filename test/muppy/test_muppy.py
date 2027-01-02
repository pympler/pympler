import doctest
import random
import unittest
import gc
import os
import subprocess
import sys
from sys import getsizeof

import pympler.muppy
from pympler import muppy


class MuppyTest(unittest.TestCase):

    def test_objects(self):
        """Test that objects returns a non-empty list."""
        self.assertTrue(len(muppy.get_objects()) > 0)

    def test_diff(self):
        """Test if the diff of to object lists is correct.

        The diff has to work in both directions, that is it has to show
        newly created objects, as well as removed objects.
        The sorting is irrelevant.
        """
        (o1, o2, o3, o4, o5, o6) = (1, 'a', 'b', 4, 5, (1,))
        list1 = [o1, o2, o3, o4]
        list2 = [o1, o2, o3, o4, o5]
        list3 = [o5, o3, o1, o4, o2]
        list4 = [o1, o2, o3, o4, o6]

        # empty lists
        expected = {'+': [], '-': []}
        self.assertEqual(muppy.get_diff([], []), expected)
        # one more entry
        expected = {'+': [o5], '-': []}
        self.assertEqual(muppy.get_diff(list1, list2), expected)
        # one more entry, but different order
        self.assertEqual(muppy.get_diff(list1, list3), expected)
        # one entry removed
        expected = {'+': [], '-': [5]}
        self.assertEqual(muppy.get_diff(list2, list1), expected)
        # one entry removed, but different order
        self.assertEqual(muppy.get_diff(list3, list1), expected)
        # one more entry of different type
        expected = {'+': [o6], '-': []}
        self.assertEqual(muppy.get_diff(list1, list4), expected)

    def test_diff_uses_identity(self):
        """Preserve order and repeats even for equal, unhashable objects."""
        shared, first, second, added = [], [], [], []
        diff = muppy.get_diff([shared, first, second, first],
                              [added, shared, shared, added])
        self.assertEqual(list(map(id, diff['+'])), [id(added), id(added)])
        self.assertEqual(list(map(id, diff['-'])),
                         [id(first), id(second), id(first)])

    def test_diff_unhashable_type(self):
        class Meta(type):
            __hash__ = None

        class Item(metaclass=Meta):
            pass

        old, shared, new = Item(), Item(), Item()
        self.assertEqual(muppy.get_diff([old, shared], [shared, new]),
                         {'+': [new], '-': [old]})

    def test_get_objects_numpy_base(self):
        """Owners of array buffers are found, although gc does not report them.

        See GitHub issue 157.
        """
        try:
            import numpy as np
        except ImportError:
            self.skipTest('NumPy not installed')
        first = np.ones(1000)
        buf = bytearray(1000)
        raw = bytes(1000)
        holder = [np.frombuffer(first), np.frombuffer(buf, dtype=np.uint8),
                  np.frombuffer(raw, dtype=np.uint8)]
        ids = {id(first), id(buf), id(raw)}
        del first, buf, raw

        found = {id(o) for o in muppy.get_objects()}

        self.assertTrue(ids <= found)
        del holder

    def test_get_referents_numpy_base(self):
        """The base of a NumPy view is one of its referents."""
        try:
            import numpy as np
        except ImportError:
            self.skipTest('NumPy not installed')
        base = np.ones(1000)
        referents = muppy.get_referents(base[:10])
        self.assertTrue(any(ref is base for ref in referents))

    def test_filter_by_type(self):
        """Test that only elements of a certain type are included,
        no elements are removed which belong to this type and
        no elements are added."""
        s = (s1, s2, s3, s4) = ('', 'a', 'b', 'a')
        t = (t1, t2) = (dict, str)
        i1 = 1
        l1 = []
        objects = [s1, s2, i1, l1, t1, t2, s3, s4]

        objects = muppy.filter(objects, Type=str)
        self.assertEqual(len(objects), len(s))
        for element in s:
            self.assertEqual(element in objects, True)

    def test_filter_by_size(self):
        """Test that only elements within the specified size boundaries
        are returned.
        Also verify that if minimum is larger than maximum an exception is
        raised."""
        minimum = 42
        maximum = 958
        objects = []
        for i in range(1000):
            objects.append(' ' * i)
        objects = muppy.filter(objects, min=minimum, max=maximum)
        self.assertTrue(len(objects) != 0)
        for o in objects:
            self.assertTrue(minimum <= getsizeof(o) <= maximum)

        self.assertRaises(ValueError, muppy.filter, objects, min=17, max=16)

    def test_get_referents(self):
        """Test that referents are included in return value.

        Per default, only first level referents should be returned.
        If specified otherwise referents from even more levels are included
        in the result set.

        Duplicates have to be removed."""
        (o1, o2, o3, o4, o5) = (1, 'a', 'b', 4, 5)
        l0 = [o1, o2]
        l1 = [10, 11, 12, 13, l0]
        l2 = [o1, o2, o3, o4, o5, l1]

        #return all objects from first level
        res = muppy.get_referents(l2, level=1)
        self.assertEqual(len(l2), len(res))
        for o in res:
            self.assertTrue(o in l2)

        # return all objects from first and second level
        res = muppy.get_referents(l2, level=2)
        self.assertEqual(len(l1) + len(l2), len(res))
        for o in res:
            self.assertTrue((o in l1) or (o in l2))

        # return all objects from all levels, but with duplicates removed
        res = muppy.get_referents(l2, level=4242)
        self.assertEqual(len(l1) + len(l2), len(res))
        for o in res:
            self.assertTrue((o in l0) or (o in l1) or (o in l2))

    def test_get_referents_depth(self):
        end = []
        leaf = [end]
        middle = [leaf]
        root = [middle]
        for level, expected in [(1, [middle]), (2, [middle, leaf]),
                                (3, [middle, leaf, end])]:
            with self.subTest(level=level):
                result = muppy.get_referents(root, level=level)
                self.assertEqual(set(map(id, result)), set(map(id, expected)))

    def test_get_referents_shared_objects(self):
        first = []
        second = []
        root = [[first, second], first]
        result = muppy.get_referents(root, level=2)
        self.assertEqual(len(result), 3)
        self.assertEqual(set(map(id, result)), {id(root[0]), id(first), id(second)})

    def test_get_referents_cycles_terminate(self):
        # A subprocess bounds the regression if traversal becomes unbounded.
        code = '''
from pympler import muppy
cycle = []
cycle.append(cycle)
result = muppy.get_referents(cycle, level=3)
assert len(result) == 1 and result[0] is cycle
left, right = [], []
left.append(right)
right.append(left)
result = muppy.get_referents(left, level=3)
assert len(result) == 2
assert set(map(id, result)) == {id(left), id(right)}
'''
        subprocess.run([sys.executable, '-c', code], check=True, timeout=5,
                       cwd=os.path.dirname(os.path.dirname(muppy.__file__)))

    def test_get_size(self):
        """Test that the return value is the sum of the size of all objects."""
        (o1, o2, o3, o4, o5) = (1, 'a', 'b', 4, 5)
        list = [o1, o2, o3, o4, o5]
        expected = 0
        for o in list:
            expected += getsizeof(o)

        self.assertEqual(muppy.get_size(list), expected)

        # do to the poor performance excluded from tests, for now
#    def test_get_usage(self):
#        """Test that the return value reflects changes to the memory usage.
#
#        For functions which leave the memory unchanged a None should be
#        returned.
#
#        Parameters of the function should be forwarded correctly.
#        """
#
#        # we need to pull some tricks here, since parsing the code, static
#        # objects are already created, e.g. parsing "a = 'some text'" will
#        # already create a string object for 'some text'. So we compute the
#        # values to use dynamically.
#
#        # check that no increase in memory usage returns None
#        a = 1
#        b = 2
#        c = 3
#        d = 4
#        e = 1
#        def function(): pass
#        expected = None
#        # XXX: Fix get_usage tests.
#        res = muppy._get_usage(function)
#        print res
#        self.assertEqual(res, expected)
#        # passing of parameter should also work
#        def function(arg):
#            a = arg
#        expected = None
#        res = muppy._get_usage(function, 42)
#        self.assertEqual(res, expected)
#        # memory leaks should be indicated
#        def function():
#            try:
#                muppy.extra_var.append(1)
#            except AttributeError:
#                muppy.extra_var = []
#        res = muppy._get_usage(function)
#        self.assertTrue(res is not None)

    def test_is_containerobject(self):
        """Test that (non-)container objects are identified correctly."""
        self.assertTrue(muppy._is_containerobject([]))
        self.assertTrue(muppy._is_containerobject((1,)))
        self.assertTrue(muppy._is_containerobject({}))
        self.assertTrue(muppy._is_containerobject(int))
        self.assertTrue(muppy._is_containerobject(type))

        self.assertFalse(muppy._is_containerobject(1))
        self.assertFalse(muppy._is_containerobject(''))

    def test_remove_duplicates(self):
        """Test that this operations returns a duplicate-free lists.

        That, is no objects are listed twice. This does not apply to objects
        with same values."""
        (o1, o2, o3, o4, o5) = (1, 'a', 'b', 'c', 5)
        objects = [o1, o2, o3, o4, o5, o5, o4, o3, o2, o1]
        expected = set(objects)
        res = muppy._remove_duplicates(objects)
        self.assertEqual(len(expected), len(res))
        for o in res:
            self.assertTrue(o in expected)

    def test_sort(self):
        """Test that objects are sorted by size."""
        objects = ['', 'a', 'ab', 'ab', 'abc', '0']
        objects = muppy.sort(objects)
        while len(objects) > 1:
            prev_o = objects.pop(0)
            self.assertTrue(getsizeof(objects[0]) >= getsizeof(prev_o),\
                 "The previous element appears to be larger than the " +\
                 "current: %s<%s" % (prev_o, objects[0]))

    def test_ignore_frame(self):
        """Test whether reference cycles are created
        """
        gc.collect()
        gc.disable()
        objs = muppy.get_objects()
        del objs
        self.assertEqual(gc.collect(), 0)
        objs = muppy.get_objects(include_frames=True)
        del objs
        self.assertEqual(gc.collect(), 0)
        gc.enable()

    def test_untracked_containers(self):
        """Test whether untracked container objects referenced by
        tracked containers are detected.
        """
        untracked = (102947109785213,)
        tracked = {'untracked': untracked, 'marker': [1]}
        self.assertTrue(gc.is_tracked(tracked))
        self.assertFalse(gc.is_tracked(untracked))
        objects = [id(o) for o in muppy.get_objects()]
        self.assertTrue(id(untracked) in objects)

    def test_nested_untracked_tuples(self):
        """Test that nested untracked tuples are returned by get_objects."""
        leaf = ''.join(['nested', '_tuple_', 'leaf'])
        inner = tuple([leaf])
        middle = tuple([inner])
        outer = tuple([middle])
        holder = [outer]
        gc.collect()
        self.assertTrue(gc.is_tracked(holder))
        self.assertFalse(gc.is_tracked(outer))
        self.assertFalse(gc.is_tracked(middle))
        self.assertFalse(gc.is_tracked(inner))
        object_ids = {id(o) for o in muppy.get_objects()}
        self.assertIn(id(outer), object_ids)
        self.assertIn(id(middle), object_ids)
        self.assertIn(id(inner), object_ids)
        self.assertIn(id(leaf), object_ids)


def suite():
    suite = unittest.TestLoader().loadTestsFromTestCase(MuppyTest)
    suite.addTest(doctest.DocTestSuite())
    return suite

if __name__ == '__main__':
    unittest.TextTestRunner(verbosity=2).run(suite())
