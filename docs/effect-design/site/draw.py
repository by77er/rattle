from math import *
out=open('dist/plate.svg','w')
def emit(s): print(s,file=out)
emit('''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 570 475"><defs><pattern id="grid" width="18" height="18" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r=".75" fill="#9eafa9"/></pattern></defs><rect x="20" y="30" width="530" height="410" fill="url(#grid)" opacity=".55"/>''')
def pt(u,v,z):
 return (283+239*u-144*v, 337+69*u+117*v-111*z- (46*sin(5*u+v+z*.9)+19*cos(6*v-u))*(.26+.37*z))
def coords(p):return '%.2f,%.2f'%p
for z in range(3):
 def loc(i,j):return pt(i/26-.5,j/19-.5,z)
 for j in range(19):
  pts=[loc(i,j) for i in range(27)]+[loc(i,j+1) for i in range(26,-1,-1)]
  emit('<polygon fill="#faf9f5" stroke="#15383a" stroke-width=".91" points="'+' '.join(map(coords,pts))+'"/>')
  for i in range(27):
   emit('<path fill="none" stroke="#15383a" stroke-width=".76" d="M%s L%s"/>'%(coords(loc(i,j)),coords(loc(i,j+1))))
 for i,j in [(6,13),(19,7),(16,16)]:
  x,y=loc(i,j)
  if z>0:
   emit('<path d="M%g %g v111" stroke="#df4720" stroke-width="2" stroke-dasharray="4 4"/>'%(x,y))
  emit('<circle cx="%g" cy="%g" r="6" stroke="#faf9f5" stroke-width="2" fill="#e3471b"/>'%(x,y))
 emit('<polyline fill="none" stroke="#e3471b" stroke-width="3.4" points="'+' '.join(coords(loc(i,13)) for i in range(7))+ ' '+' '.join(coords(loc(6,j)) for j in range(13,6,-1))+' '+' '.join(coords(loc(i,7)) for i in range(6,27))+'"/>')
 x,y=loc(26,3)
 emit('<path d="M%g %g l20 -22 H541" fill="none" stroke="#22494a"/><text x="541" y="%g" text-anchor="end" fill="#15383a" font-family="monospace" font-size="14">%s</text>'%(x,y,y-29,['x86-64','MIR','SOURCE'][z]))
emit('</svg>')
