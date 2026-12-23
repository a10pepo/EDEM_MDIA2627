-- Empleados que cobran menos que la media
-- Calcula el salario medio en una subconsulta y muestra quién cobra por debajo.
SELECT nombre, salario
FROM empleados
WHERE salario < (SELECT AVG(salario) FROM empleados)
ORDER BY salario;

-- Empleado con el salario más alto
-- Calcula el salario máximo con una subconsulta y muestra quién cobra esa cantidad.
SELECT nombre, salario
FROM empleados
WHERE salario = (SELECT MAX(salario) FROM empleados);

-- Empleados del departamento de Tecnología
-- Busca el ID de Tecnología por nombre y muestra los empleados asignados a ese departamento.
SELECT nombre, salario
FROM empleados
WHERE departamento_id = (
    SELECT id
    FROM departamentos
    WHERE nombre = 'Tecnología'
);